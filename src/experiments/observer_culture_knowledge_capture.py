"""Opt-in culture-and-knowledge capture over one finalized ordinary run.

The driver is a trusted experiment wrapper. It owns no simulation authority,
installs no runtime callback, and never changes the scientific result. It
reuses the native macro collectors' contiguous-boundary discipline and samples
ordinary culture sources only at exact positive 32-tick boundaries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from experiments.ideology_like_systems_capture import (
        IdeologyLikeSystemsSealedInputs,
    )
    from experiments.religion_like_systems_capture import (
        ReligionLikeSealedInputs,
    )

from simulation.observer_culture_knowledge import (
    CULTURE_KNOWLEDGE_SAMPLE_INTERVAL,
)
from simulation.observer_culture_source import ObserverCultureSourceSet
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)

__all__ = [
    "MIN_CULTURE_KNOWLEDGE_HORIZON",
    "CultureKnowledgeCapture",
    "CultureKnowledgeCaptureOptions",
    "CultureKnowledgeCaptureResult",
    "CultureKnowledgeCaptureStatus",
    "run_with_culture_knowledge_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_culture_knowledge_capture"
)

MIN_CULTURE_KNOWLEDGE_HORIZON: Final[int] = 32
CultureKnowledgeCaptureStatus = Literal[
    "disabled",
    "unsupported",
    "captured",
    "partial",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class CultureKnowledgeCaptureOptions:
    """Explicit optional macro studies; omitted studies stay unavailable."""

    codebook: object | None = None
    religion_study: object | None = None

    def __post_init__(self) -> None:
        if self.codebook is None and self.religion_study is None:
            _LOG.debug("culture_knowledge_capture_macro_studies_absent")
        _LOG.debug(
            "culture_knowledge_capture_options ideology=%s religion=%s",
            self.codebook is not None,
            self.religion_study is not None,
        )


@dataclass(frozen=True, slots=True)
class CultureKnowledgeCapture:
    """Private in-process capture value; never a public result schema."""

    run_id: str
    terminal_boundary: int
    result: SimulationRunnerResult
    samples: tuple[ObserverCultureSourceSet, ...]
    failed_boundaries: tuple[int, ...]
    ideology: IdeologyLikeSystemsSealedInputs | None
    religion: ReligionLikeSealedInputs | None
    ideology_codebook: object | None
    religion_study: object | None
    status: CultureKnowledgeCaptureStatus
    reason_code: str | None


@dataclass(frozen=True, slots=True)
class CultureKnowledgeCaptureResult:
    result: SimulationRunnerResult
    status: CultureKnowledgeCaptureStatus
    reason_code: str | None = None
    capture: CultureKnowledgeCapture | None = None


def _supported(runner: SimulationRunner) -> tuple[bool, str | None]:
    max_ticks = runner.config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < MIN_CULTURE_KNOWLEDGE_HORIZON
        or max_ticks > 512
    ):
        return False, "horizon_unsupported"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    return True, None


async def _sample_ordinary(
    runner: SimulationRunner,
    samples: list[ObserverCultureSourceSet],
    failed: list[int],
) -> bool:
    boundary = runner.ticks_committed
    if boundary <= 0:
        return False
    if samples and samples[-1].boundary_tick == boundary:
        return False
    try:
        source = await runner.export_observer_culture_boundary()
    except Exception:
        failed.append(boundary)
        _LOG.warning(
            "culture_knowledge_sample_failed run_id=%s boundary=%s "
            "reason=source_failed",
            runner.run_id.value,
            boundary,
        )
        return False
    if type(source) is not ObserverCultureSourceSet:
        failed.append(boundary)
        return False
    if source.run_id != runner.run_id.value or source.boundary_tick != boundary:
        failed.append(boundary)
        return False
    samples.append(source)
    _LOG.debug(
        "culture_knowledge_sample_accepted run_id=%s boundary=%s revision=%s",
        source.run_id,
        source.boundary_tick,
        source.state_revision,
    )
    return True


async def _run_and_capture(
    runner: SimulationRunner, options: CultureKnowledgeCaptureOptions | None
) -> CultureKnowledgeCaptureResult:
    if options is None:
        result = await runner.run()
        _LOG.debug(
            "culture_knowledge_capture_disabled run_id=%s",
            result.run_id.value,
        )
        return CultureKnowledgeCaptureResult(
            result=result, status="disabled", reason_code="capture_disabled"
        )
    if type(options) is not CultureKnowledgeCaptureOptions:
        raise TypeError("options must be CultureKnowledgeCaptureOptions or None")
    supported, reason = _supported(runner)
    if not supported:
        result = await runner.run()
        _LOG.debug(
            "culture_knowledge_capture_unsupported run_id=%s reason=%s",
            result.run_id.value,
            reason,
        )
        return CultureKnowledgeCaptureResult(
            result=result, status="unsupported", reason_code=reason
        )

    ideology_accumulator = None
    ideology_codebook = options.codebook
    if ideology_codebook is not None:
        from experiments.ideology_like_systems_capture import (
            _Accumulator as _IdeologyAccumulator,
        )
        from experiments.ideology_like_systems_capture import (
            _capture_supported as _ideology_supported,
        )
        from experiments.ideology_like_systems_capture import (
            _sample_boundary as _ideology_sample,
        )
        from simulation.ideology_belief_evidence import BeliefThemeCodebook

        if type(ideology_codebook) is not BeliefThemeCodebook:
            raise TypeError("codebook must be a BeliefThemeCodebook")
        ok, _ = _ideology_supported(runner, ideology_codebook)
        if not ok:
            ideology_codebook = None
        else:
            ideology_accumulator = _IdeologyAccumulator(
                run_id=runner.run_id.value,
                codebook_digest=ideology_codebook.digest,
                boundaries=[],
            )

    religion_accumulator = None
    religion_study = options.religion_study
    if religion_study is not None:
        from experiments.religion_like_systems_capture import (
            _Accumulator as _ReligionAccumulator,
        )
        from experiments.religion_like_systems_capture import (
            _capture_supported as _religion_supported,
        )
        from experiments.religion_like_systems_capture import (
            _sample_boundary as _religion_sample,
        )
        from simulation.religion_like_evidence import ReligionLikeStudy

        if type(religion_study) is not ReligionLikeStudy:
            raise TypeError("religion_study must be a ReligionLikeStudy")
        ok, _ = _religion_supported(runner, religion_study)
        if not ok:
            religion_study = None
        else:
            religion_accumulator = _ReligionAccumulator(
                run_id=runner.run_id.value,
                study_digest=religion_study.digest,
                boundaries=[],
            )

    await runner.initialize_finalized_boundary()
    _LOG.info(
        "culture_knowledge_capture_start run_id=%s horizon=%s ideology=%s religion=%s",
        runner.run_id.value,
        runner.config.stop_policy.max_ticks,
        ideology_accumulator is not None,
        religion_accumulator is not None,
    )
    samples: list[ObserverCultureSourceSet] = []
    failed: list[int] = []
    status: CultureKnowledgeCaptureStatus = "captured"

    if ideology_accumulator is not None and ideology_codebook is not None:
        try:
            await _ideology_sample(
                runner,
                accumulator=ideology_accumulator,
                codebook=ideology_codebook,
            )
        except Exception:
            ideology_accumulator.seal("capture_failed", stage="baseline")
            status = "partial"
    if religion_accumulator is not None and religion_study is not None:
        try:
            await _religion_sample(
                runner,
                accumulator=religion_accumulator,
                study=religion_study,
            )
        except Exception:
            religion_accumulator.seal("capture_failed", stage="baseline")
            status = "partial"

    stop_reason: RunnerStopReasonCode | None = None
    aborted = False
    while stop_reason is None:
        receipt = await runner.run_tick()
        if receipt.status is RunnerAttemptStatus.ABORTED:
            aborted = True
            stop_reason = (
                receipt.stop_reason
                if receipt.stop_reason is not None
                else RunnerStopReasonCode.AUTHORITY_FAILURE
            )
            break
        stop_reason = receipt.stop_reason
        if (
            stop_reason is None
            and runner.ticks_committed >= runner.config.stop_policy.max_ticks
        ):
            stop_reason = RunnerStopReasonCode.MAX_TICKS
        if stop_reason is not None:
            continue
        if (
            ideology_accumulator is not None
            and not ideology_accumulator.sealed
            and ideology_codebook is not None
        ):
            try:
                await _ideology_sample(
                    runner,
                    accumulator=ideology_accumulator,
                    codebook=ideology_codebook,
                )
            except Exception:
                ideology_accumulator.seal("capture_failed", stage="tick")
                status = "partial"
        if (
            religion_accumulator is not None
            and not religion_accumulator.sealed
            and religion_study is not None
        ):
            try:
                await _religion_sample(
                    runner,
                    accumulator=religion_accumulator,
                    study=religion_study,
                )
            except Exception:
                religion_accumulator.seal("capture_failed", stage="tick")
                status = "partial"
        boundary = runner.ticks_committed
        if boundary > 0 and boundary % CULTURE_KNOWLEDGE_SAMPLE_INTERVAL == 0:
            if not await _sample_ordinary(runner, samples, failed):
                status = "partial"

    result = await runner.finish_run(stop_reason)
    result_stop = getattr(result, "stop_reason", None)
    if aborted or (
        type(result_stop) is RunnerStopReasonCode
        and is_failure_stop_reason(result_stop)
    ):
        return CultureKnowledgeCaptureResult(
            result=result, status="unavailable", reason_code="scientific_abort"
        )
    if (
        type(result_stop) is RunnerStopReasonCode
        and result_stop is RunnerStopReasonCode.CANCELLED
    ):
        return CultureKnowledgeCaptureResult(
            result=result, status="unavailable", reason_code="run_cancelled"
        )

    terminal = result.ticks_committed
    if terminal > 0 and (not samples or samples[-1].boundary_tick != terminal):
        if not await _sample_ordinary(runner, samples, failed):
            status = "partial"
    if ideology_accumulator is not None and not ideology_accumulator.sealed:
        if ideology_codebook is not None:
            try:
                await _ideology_sample(
                    runner,
                    accumulator=ideology_accumulator,
                    codebook=ideology_codebook,
                )
            except Exception:
                ideology_accumulator.seal("capture_failed", stage="terminal")
                status = "partial"
    if religion_accumulator is not None and not religion_accumulator.sealed:
        if religion_study is not None:
            try:
                await _religion_sample(
                    runner,
                    accumulator=religion_accumulator,
                    study=religion_study,
                )
            except Exception:
                religion_accumulator.seal("capture_failed", stage="terminal")
                status = "partial"

    from experiments.ideology_like_systems_capture import (
        _seal_inputs as _ideology_seal,
    )
    from experiments.religion_like_systems_capture import (
        _seal_inputs as _religion_seal,
    )

    ideology_sealed = (
        _ideology_seal(ideology_accumulator, ticks_committed=terminal)
        if ideology_accumulator is not None
        else None
    )
    religion_sealed = (
        _religion_seal(religion_accumulator, ticks_committed=terminal)
        if religion_accumulator is not None
        else None
    )
    if (ideology_sealed is not None and ideology_sealed.seal_reason is not None) or (
        religion_sealed is not None and religion_sealed.seal_reason is not None
    ):
        status = "partial" if status != "unavailable" else status
    if not samples:
        return CultureKnowledgeCaptureResult(
            result=result, status="unavailable", reason_code="no_sample"
        )
    capture = CultureKnowledgeCapture(
        run_id=result.run_id.value,
        terminal_boundary=terminal,
        result=result,
        samples=tuple(samples),
        failed_boundaries=tuple(sorted(set(failed))),
        ideology=ideology_sealed,
        religion=religion_sealed,
        ideology_codebook=options.codebook,
        religion_study=options.religion_study,
        status=status,
        reason_code=None,
    )
    _LOG.info(
        "culture_knowledge_capture_complete run_id=%s status=%s samples=%s "
        "failed=%s ideology=%s religion=%s",
        capture.run_id,
        status,
        len(capture.samples),
        len(capture.failed_boundaries),
        ideology_sealed is not None,
        religion_sealed is not None,
    )
    return CultureKnowledgeCaptureResult(result=result, status=status, capture=capture)


async def run_with_culture_knowledge_capture(
    runner: SimulationRunner,
    options: CultureKnowledgeCaptureOptions | None = None,
) -> CultureKnowledgeCaptureResult:
    """Run once with optional culture-and-knowledge source capture."""

    return await _run_and_capture(runner, options)
