"""The per-file loop of a book pass.

``precount_chunks`` counts (and prepares, once) every file's chunks before the
first one is translated. ``process_content_files`` walks the spine, skips
what earlier passes finished, translates each remaining file through
``document_translation.translate_document``, folds its outcome into the
``BookRunState`` and checkpoints it.

The pass runs on a book-wide window: ``_file_window`` opens as many files at
once as it takes to fill the configured chunk budget, and every file's chunk
requests pass through one shared semaphore (``EpubRun.request_gate``).
Consuming a file's outcome - counters, chunk maps, checkpoint - stays strictly
index-ordered, because the checkpoint pointer is a contiguous prefix and
resume depends on it.
"""

import math
import os
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from lxml import etree

from src.core.llm.exceptions import RateLimitError
from src.core.progress import ProgressReporter

from .archive import parse_xhtml, read_text, resolve_content_path
from .body_serializer import find_body
from .book_checkpoint import save_file_checkpoint
from .book_resume import add_file_prior_counts, begin_pass, chunk_projections, load_partial_state
from .book_state import BookRunState
from .document_translation import prepare_document, translate_document
from .html_utils import is_text_free_chunk
from .run_context import EpubRun, FileTask, PreparedDocument


class ChunkPrecount(NamedTuple):
    """Chunk precount of a book's source files.

    Attributes:
        total_chunks: Chunks of the whole book.
        chunks_per_file: Chunks per spine index (0 for a missing or broken file).
        prepared: Spine index -> PreparedDocument, for the files asked for.
        text_free_chunks: Chunks with no translatable character, which the
            chunk loop passes through without an LLM call (placeholder mode
            only; 0 in Plain Text Mode). The job verdict needs them to tell
            "nothing could be translated" from "some units needed no work".
    """

    total_chunks: int
    chunks_per_file: List[int]
    prepared: Dict[int, PreparedDocument]
    text_free_chunks: int = 0


class FileResult(NamedTuple):
    """Outcome of one file: the translated tree, success, metrics, source text."""

    doc_root: Optional[etree._Element]
    success: bool
    stats: Any
    source_text: Optional[str]


class PendingFile(NamedTuple):
    """One spine file this pass still owes."""

    file_idx: int
    content_href: str
    retry_indices: Optional[List[int]]


class TranslatedFile(NamedTuple):
    """A file translated but not yet folded into the book state.

    Translation and bookkeeping are split so several files can be in flight:
    ``_translate_file`` returns this payload, and ``_commit_file`` consumes it
    in spine order. Everything the commit needs travels in the payload, so no
    shared counter is touched while other files are still being translated.
    """

    file_idx: int
    content_href: str
    file_path: str
    chunks_in_this_file: int
    already_translated: bool
    result: FileResult


async def precount_chunks(
    content_files: list,
    opf_dir: str,
    max_tokens_per_chunk: int,
    log_callback: Optional[Callable] = None,
    plain_text_mode: bool = False,
    keep_prepared_from: Optional[int] = None,
    keep_emphasis: bool = False,
) -> ChunkPrecount:
    """Count chunks across all XHTML files for accurate progress tracking.

    In placeholder mode each file goes through ``prepare_document`` on its own
    parse, so the chunks are computed once: the result is kept for the files at
    index ``keep_prepared_from`` or above (None keeps none). Files below it are
    the ones a resume restores from the checkpoint, whose copies on disk are
    translations by the time they are processed, so their source chunks must
    never be handed to the translator.

    When plain_text_mode is True, counts chunks using the plain-text pipeline
    (paragraphs joined by \\n\\n then chunked by TokenChunker) instead of the
    HTML-aware chunker, and keeps nothing. ``keep_emphasis`` (Plain Text
    Mode only) extracts the paragraphs with their emphasis markers, exactly
    as plain_text_document sends them, so the counts match what is sent.
    """
    chunks_per_file: List[int] = []
    prepared: Dict[int, PreparedDocument] = {}
    total_chunks = 0
    text_free_chunks = 0

    if log_callback:
        log_callback("epub_precount_start", f"📊 Analyzing {len(content_files)} files for progress tracking...")

    for idx, content_href in enumerate(content_files):
        file_path = resolve_content_path(opf_dir, content_href)
        chunk_count, document = await _count_file(
            file_path, max_tokens_per_chunk, plain_text_mode, keep_emphasis)
        chunks_per_file.append(chunk_count)
        total_chunks += chunk_count
        if document is not None:
            text_free_chunks += sum(
                1 for chunk in document.chunks
                if is_text_free_chunk(chunk.get('text', ''), document.placeholder_format))
        if document is not None and keep_prepared_from is not None and idx >= keep_prepared_from:
            prepared[idx] = document

    if log_callback:
        log_callback("epub_precount_complete",
                     f"📊 Found {total_chunks} total chunks across {len(content_files)} files")

    return ChunkPrecount(total_chunks, chunks_per_file, prepared, text_free_chunks)


async def _count_file(file_path: str, max_tokens_per_chunk: int, plain_text_mode: bool,
                      keep_emphasis: bool = False) -> Tuple[int, Optional[PreparedDocument]]:
    """One file's chunk count (0 on any failure) and, in placeholder mode, its chunks."""
    if not os.path.exists(file_path):
        return 0, None
    try:
        doc_root = parse_xhtml(await read_text(file_path))
        if plain_text_mode:
            return _precount_chunks_plain_text(doc_root, max_tokens_per_chunk, keep_emphasis), None
        document = prepare_document(doc_root, max_tokens_per_chunk)
        if document is None:
            return 0, None
        return document.chunk_count, document
    except Exception:
        return 0, None


def _precount_chunks_plain_text(doc_root, max_tokens_per_chunk: int,
                                keep_emphasis: bool = False) -> int:
    """Count chunks for one XHTML file using the plain-text-mode pipeline.

    Returns 0 on any failure (matches the normal-path behavior).
    """
    try:
        from .plain_extractor import extract_plain_paragraphs
        from src.core.common.plain_text_pipeline import build_plain_segments

        body = find_body(doc_root)
        if body is None:
            return 0

        paragraphs, _, _, _ = extract_plain_paragraphs(body, keep_emphasis=keep_emphasis)
        if not paragraphs:
            return 0

        return len(build_plain_segments(paragraphs, max_tokens_per_chunk,
                                        keep_emphasis=keep_emphasis))
    except Exception:
        return 0


async def translate_xhtml_file(run: EpubRun, task: FileTask) -> FileResult:
    """Read, parse and translate one XHTML file, resuming from its partial state."""
    if not os.path.exists(task.file_path):
        run.log("epub_file_not_found", f"WARNING: File '{task.href}' not found, skipped.")
        return FileResult(None, False, None, None)

    if run.can_checkpoint:
        task.resume_state = run.checkpoint_manager.load_xhtml_partial_state(
            run.translation_id, task.href)
        if task.resume_state:
            run.log("xhtml_resume_detected",
                    f"📂 Resuming '{task.href}' from chunk "
                    f"{task.resume_state.current_chunk_index}/{len(task.resume_state.chunks)}")

    try:
        source_text = await read_text(task.file_path)
        doc_root = parse_xhtml(source_text)
        success, stats = await translate_document(doc_root, run, task)
        return FileResult(doc_root, success, stats, source_text)

    except etree.XMLSyntaxError as e:
        run.log("epub_xml_error", f"XML error in '{task.href}': {e}")
        return FileResult(None, False, None, None)
    except Exception as e:
        # Re-raise RateLimitError to trigger auto-pause
        if isinstance(e, RateLimitError):
            raise
        run.log("epub_file_error", f"Error processing '{task.href}': {e}")
        return FileResult(None, False, None, None)


async def process_content_files(run: EpubRun, book: BookRunState) -> BookRunState:
    """Translate every spine file this pass owes, in reading order.

    ``book`` arrives with the precount and the restored documents; it leaves
    with the outcome of the pass (documents to write, counters, the chunk
    maps, ``was_interrupted``).
    """
    book.progress = ProgressReporter(run.ctx.stats_callback)
    begin_pass(run, book)
    resume_from_index = run.ctx.resume_from_index

    pending = _pending_files(book, resume_from_index)
    window = _file_window(run, book, pending)
    if window > 1:
        run.log("epub_book_window",
                f"⚡ Book-wide window: up to {window} files in flight, "
                f"{max(1, int(run.parallel_workers))} concurrent chunks")

    def stop() -> bool:
        """No new file is started once the job is interrupted or rate-limited."""
        return bool(run.interrupted() or book.was_interrupted)

    rate_limit_error: Optional[BaseException] = None
    try:
        if window <= 1:
            for item in pending:
                if stop():
                    break
                _commit_file(run, book, await _translate_file(run, book, item))
        else:
            await _run_windowed(run, book, pending, window, stop)
    except RateLimitError as exc:  # noqa: BLE001 - re-raised below, after state settles
        rate_limit_error = exc
    finally:
        if stop() and not book.was_interrupted:
            book.was_interrupted = True
            run.log("epub_translation_interrupted",
                    f"Translation interrupted after {book.completed_files}/{book.total_files} files")

    _log_emphasis_summary(run)
    if rate_limit_error is not None:
        raise rate_limit_error
    return book


async def _run_windowed(run: EpubRun, book: BookRunState, pending: List[PendingFile],
                        window: int, stop: Callable[[], bool]) -> None:
    """Translate `pending` with up to `window` files open, committing in order.

    ``iter_ordered_concurrent`` keeps the file pool full and hands outcomes back
    in spine order, which is exactly the invariant the checkpoint pointer needs:
    a file's chunks, counters and checkpoint entry are only written once every
    earlier file of this pass has been committed.
    """
    from src.core.common.parallel import aclosing, iter_ordered_concurrent

    async def translate(item: PendingFile) -> TranslatedFile:
        return await _translate_file(run, book, item)

    async with aclosing(iter_ordered_concurrent(
            pending, window, translate, stop)) as stream:
        async for item, outcome in stream:
            if isinstance(outcome, BaseException):
                # RateLimitError pauses the job; anything else is a real bug and
                # must surface. Files already committed keep their checkpoint.
                book.was_interrupted = True
                run.log("epub_translation_interrupted",
                        f"Translation interrupted at file "
                        f"{item.file_idx + 1}/{book.total_files}")
                raise outcome
            _commit_file(run, book, outcome)


def _pending_files(book: BookRunState, resume_from_index: int) -> List[PendingFile]:
    """Spine files this pass owes, in reading order.

    A file below the resume pointer is skipped unless a retry ticket re-enters
    it; a restored file already seeded ``completed_files``, and counting it
    again here reportes twice the book's file count after a resume.
    """
    pending: List[PendingFile] = []
    for file_idx, content_href in enumerate(book.content_files):
        # Skip if already processed (resume), unless the file still holds
        # unfinished chunks and has a partial state to re-enter it with.
        retry_indices = book.retry_tickets.get(content_href)
        if file_idx < resume_from_index and not retry_indices:
            if resolve_content_path(book.opf_dir, content_href) not in book.parsed_docs:
                book.completed_files += 1
            continue
        pending.append(PendingFile(file_idx, content_href, retry_indices))
    return pending


def _file_window(run: EpubRun, book: BookRunState, pending: List[PendingFile]) -> int:
    """How many files to keep open at once to fill the chunk budget.

    A file contributes at most its own chunk count to the shared gate, so the
    window is sized from the book's average chunk count: 246 chunks over 33
    files means ~8 files to fill 64 chunk slots. Opening more would only queue
    coroutines inside the gate; opening fewer leaves slots idle. Capped by
    ``MAX_CONCURRENT_FILES`` so a book of one-chunk files cannot hold hundreds
    of parsed documents in memory at once.
    """
    from src.config import MAX_CONCURRENT_FILES

    workers = max(1, int(run.parallel_workers))
    if len(pending) <= 1 or workers <= 1:
        return 1
    per_file = [max(1, book.chunks_in_file(item.file_idx)) for item in pending]
    mean = sum(per_file) / len(per_file)
    needed = math.ceil(workers / mean) if mean else workers
    return max(1, min(len(pending), max(1, int(needed)), MAX_CONCURRENT_FILES))


def _log_emphasis_summary(run: EpubRun) -> None:
    """One book-level line for Plain Text Mode italics (issue #352)."""
    totals = run.emphasis_totals
    if not (run.plain_text_keep_emphasis and totals.get("source_spans")):
        return
    recovered = totals.get("recovered_spans", 0)
    recovered_note = f"{recovered} recovered from Markdown *...*, " if recovered else ""
    run.log("plain_text_emphasis_summary",
            f"Italics kept: {totals.get('kept_spans', 0)}/{totals['source_spans']} spans "
            f"({recovered_note}{totals.get('rejected_paragraphs', 0)} paragraphs "
            f"fell back to plain)")


async def _translate_file(run: EpubRun, book: BookRunState,
                          item: PendingFile) -> TranslatedFile:
    """Translate one file and return its payload, touching no book counter.

    This is the concurrent half: several of these run at once, throttled by the
    shared ``request_gate``. The only shared state it mutates is
    ``book.run_prior_counts`` (one key per re-entered file, written before that
    file's translation), and ``book.prepared`` (popped once per file).
    """
    file_idx, content_href, retry_indices = item.file_idx, item.content_href, item.retry_indices
    if retry_indices:
        run.log("epub_retry_file",
                f"Re-entering {content_href} to retry "
                f"{len(retry_indices)} unfinished chunk(s): {retry_indices}")

    file_path = resolve_content_path(book.opf_dir, content_href)
    chunks_in_this_file = book.chunks_in_file(file_idx)
    # A re-entered file is already in parsed_docs (it came from the restored
    # documents, which seeded completed_files), so its successful translation
    # must not be counted a second time.
    already_translated = file_path in book.parsed_docs

    # Fold this file's already-counted work into the per-run baseline before
    # it is translated (the chunk loop overwrites its partial state as it
    # goes, so it has to be read now). Only files that were entered in an
    # earlier pass can have one: a file the loop completed had its state
    # deleted, and files above the pointer were never touched.
    if run.ctx.resume_from_index > 0:
        add_file_prior_counts(book.run_prior_counts, run.checkpoint_manager,
                              run.translation_id, content_href)

    run.log("epub_file_translate_start",
            f"Translating file {file_idx + 1}/{book.total_files}: {content_href} ({chunks_in_this_file} chunks)")

    task = FileTask(
        href=content_href,
        file_path=file_path,
        stats_callback=_file_stats_hook(run, book),
        prepared=book.take_prepared(file_idx),
        global_total_chunks=book.total_chunks,
        # Chunks of the files committed so far. With several files in flight
        # this is a lower bound on "all previous files", which is all the
        # live progress display needs: the exact figure is written by the
        # ordered commit below.
        global_completed_chunks=book.completed_chunks,
    )
    result = await translate_xhtml_file(run, task)
    return TranslatedFile(file_idx, content_href, file_path, chunks_in_this_file,
                          already_translated, result)


def _commit_file(run: EpubRun, book: BookRunState, payload: TranslatedFile) -> None:
    """Fold one finished file into the book state, checkpoint included.

    Called strictly in spine order (see :func:`_run_windowed`): the checkpoint
    pointer is a contiguous prefix and resume re-enters from it, so a file may
    never be committed ahead of an earlier one.
    """
    file_idx, content_href = payload.file_idx, payload.content_href
    file_path, result = payload.file_path, payload.result

    _advance_chunk_progress(run, book, payload.chunks_in_this_file, result.stats)
    if result.stats:
        book.accumulated.merge(result.stats)

    # What this file still owes, read from the partial state the chunk loop
    # just wrote. This has to happen BEFORE the post-file stats report below
    # (so 'unfinished_chunks'/'unfinished_files' reflect this file's own
    # outcome instead of lagging by one file) and BEFORE save_file_checkpoint,
    # which deletes that state when the file comes back clean.
    state_after = load_partial_state(run.checkpoint_manager, run.translation_id, content_href)
    file_unfinished, file_untranslated, file_degraded = chunk_projections(state_after)
    book.record_file_units(content_href, file_unfinished, file_untranslated, file_degraded)

    if result.stats:
        book.emit()

    _record_outcome(run, book, file_idx, content_href, file_path, result,
                    payload.already_translated)

    if run.can_checkpoint and result.success and result.doc_root is not None:
        book.last_completed_file_idx = max(book.last_completed_file_idx, file_idx)
        return save_file_checkpoint(
            run.checkpoint_manager, run.translation_id, book.last_completed_file_idx,
            content_href, result.doc_root, file_path, book.temp_dir, run.log_callback,
            total_chunks=book.total_chunks,
            completed_chunks=book.completed_chunks,
            failed_chunks=book.accumulated.failed_chunks,
            epub_accumulated_stats=book.accumulated.snapshot_accumulated(),
            unfinished_units=book.unfinished_units,
            file_unfinished=file_unfinished,
            degraded_units=book.degraded_units,
            file_degraded=file_degraded
        )
    return None


def _file_stats_hook(run: EpubRun, book: BookRunState) -> Callable[[Dict], None]:
    """Turn the current file's stats into book stats (accumulated + this file)."""
    def file_stats_wrapper(file_stats_dict: Dict) -> None:
        if not run.ctx.stats_callback:
            return
        # The current file's completed chunks (its progress payload, see
        # TranslationMetrics.report_progress). `book.completed_chunks` still
        # excludes this file: it is only advanced once the file returns.
        current_file_completed = file_stats_dict.get('completed_chunks', 0)
        # The fallback counters are included so the Fallbacks stat card
        # updates live. `unfinished_units` still reflects the picture as of the
        # *previous* file at this point (the current file's own outcome is only
        # known once it returns) - an accepted one-file lag for this live
        # mid-file callback; the post-file emit is exact.
        book.emit(book.completed_chunks + current_file_completed, file_stats_dict)
    return file_stats_wrapper


def _advance_chunk_progress(run: EpubRun, book: BookRunState,
                            chunks_in_this_file: int, file_stats) -> None:
    """Update the global chunk counter after a file.

    A fully-translated file contributes all its chunks. On interruption the
    file stopped early, so count only the chunks actually processed —
    otherwise the bar jumps to 100% at the moment of pausing and then drops on
    resume. Clean runs are unaffected (processed == chunks_in_this_file when
    the file completes).
    """
    if run.interrupted() and file_stats is not None:
        book.completed_chunks += min(chunks_in_this_file, file_stats.processed_chunks)
    else:
        book.completed_chunks += chunks_in_this_file


def _record_outcome(run: EpubRun, book: BookRunState, file_idx: int, content_href: str,
                    file_path: str, result: FileResult, already_translated: bool) -> None:
    """Keep the file's document for the write-back and count it."""
    if result.success and result.doc_root is not None:
        book.parsed_docs[file_path] = result.doc_root
        book.failed_doc_paths.discard(file_path)
        if not already_translated:
            book.completed_files += 1
    elif not result.success and result.doc_root is not None:
        # A failed (or interrupted) file is written back exactly as it was
        # read: the translated tree went through boilerplate removal and ruby
        # folding, so writing it would drop content the source still has. For
        # a re-entered file the text read is the restored translated copy,
        # which is what has to be kept.
        book.parsed_docs[file_path] = parse_xhtml(result.source_text)
        book.failed_doc_paths.add(file_path)
        book.failed_files += 1
        run.log("epub_file_translate_failed",
                f"Failed to translate file {file_idx + 1}/{book.total_files}: {content_href}")
    else:
        book.failed_files += 1
