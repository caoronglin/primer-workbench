import ContextHelp from "@/shared/components/feedback/ContextHelp";
import { useEffect, useMemo, useState, useRef } from "react";
import { useForm, Controller } from "react-hook-form";
import {
  Play,
  RotateCcw,
  Upload,
  ChevronDown,
  ChevronRight,
  Settings2,
  Database,
  Trash2,
  FilePlus2,
  Loader2,
  MapPin,
  Save,
  X,
  Eye,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import SequencePreview from "@/shared/components/data-display/SequencePreview"
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { useT, useI18n } from "@/shared/lib/i18n";
import FormField from "@/shared/components/forms/FormField";
import NumberRangeInput from "@/shared/components/forms/NumberRangeInput";
import StatusMessage from "@/shared/components/feedback/StatusMessage";
import ProgressBar from "@/shared/components/feedback/ProgressBar";
import ConfirmDialog from "@/shared/components/feedback/ConfirmDialog";
import AlertDialog from "@/shared/components/feedback/AlertDialog";
import { useDebouncedStorage } from "@/shared/hooks/useDebouncedStorage";
import { parseRegions, regionsToPreview } from "@/shared/lib/regions";
import { useCancelJob } from "@/features/jobs/useJobHistory";
import {
  formatBytes,
  MAX_GENOME_UPLOAD_SIZE,
  validateUploadFile,
} from "@/shared/lib/upload-utils";
import SequenceMetrics from "@/shared/components/data-display/SequenceMetrics";
import ResultsPanel from "@/features/results/ResultsPanel";
import GenomeContextPanel, {
  GENOME_CONTEXT_PAGE_SIZES,
  GENOME_CONTEXT_WINDOW_SIZES,
} from "./GenomeContextPanel";
import {
  mergeSpecificityReports,
  mergeCombinedSpecificityReports,
} from "./specificityRanking";
export {
  mergeSpecificityReports,
  mergeCombinedSpecificityReports,
} from "./specificityRanking";
import {
  useDesignPrimers,
  useLocalPairSpecificity,
  useGenomes,
  useGenome,
  useGenomeRegion,
  useGenomeRegionWindow,
  useGenomeFeatures,
  useGenomeFeatureTypes,
  useUploadGenome,
  useUploadGenomeSupportingFiles,
  useDeleteGenome,
  useJob,
  useSaveTemplate,
} from "@/shared/api/hooks";
import {
  parseFastaRecords,
  validateSequenceText,
} from "@/shared/lib/sequence-utils";
import {
  SEQUENCE_TEXT_ACCEPT,
  readSequenceFileText,
} from "@/shared/lib/sequenceFile";
import {
  DESIGN_PARAM_SECTIONS,
  parsePrimer3Value,
  designParamHelp,
} from "@/primer3-design-params";

export function genomeHasRepeatAnnotation(genome) {
  return Boolean(genome?.has_repeat || genome?.annotation_filenames?.repeat);
}

// Bio-file extensions accepted by the reference upload. BGZF (`.bgz` / `.bgzf`)
// is a block-level gzip variant the backend can seek inside, so it is accepted
// wherever plain gzip (`.gz`) is. `accept` and the client-side validation read
// the same arrays so a file that the picker offers is never rejected locally.
export const REFERENCE_FASTA_EXTENSIONS = [
  ".fa",
  ".fasta",
  ".fna",
  ".fas",
  ".gz",
  ".bgz",
  ".bgzf",
];
export const REFERENCE_FASTA_ACCEPT = REFERENCE_FASTA_EXTENSIONS.join(",");
export const REFERENCE_ANNOTATION_EXTENSIONS = [
  ".gff",
  ".gff3",
  ".gtf",
  ".bed",
  ".gz",
  ".bgz",
  ".bgzf",
];
export const REFERENCE_ANNOTATION_ACCEPT =
  REFERENCE_ANNOTATION_EXTENSIONS.join(",");

// Workflow demo only: a short GAPDH fragment to try the design flow without
// preparing a sequence first. It is not a validated assay design.
export const EXAMPLE_SEQUENCE =
  "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC" +
  "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA" +
  "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT" +
  "CCAAGGAGTAAGACCCCTGGACCACCAGCCCCAGCAAGAGCACAAGAGGAAGAGAGAGACCCTCACTGCTGGG" +
  "AGTCCCTGCCACACTCAGTCCCCCACCACACTGAATCTCCCCTCCTCACAGTTGCCATGTAGACCCCTTGAAGA" +
  "GGGAGGGGGCCTAGGGAGCCGCACCTTGTCATGTACCATCAATAAAGTACCCTGTGCTCAACC";

export function getSpecificityCandidates(result) {
  return Array.isArray(result?.screening_candidates) &&
    result.screening_candidates.length > 0
    ? result.screening_candidates
    : Array.isArray(result?.pairs)
      ? result.pairs
      : [];
}

export function prioritizeDiversePairs(pairs) {
  if (!Array.isArray(pairs)) return [];
  const usedLeft = new Set();
  const usedRight = new Set();
  const diverse = [];
  const repeated = [];
  pairs.forEach((pair) => {
    const left = String(pair?.left_seq || "")
      .replace(/\s+/g, "")
      .toUpperCase();
    const right = String(pair?.right_seq || "")
      .replace(/\s+/g, "")
      .toUpperCase();
    const sharesPrimer =
      (left && usedLeft.has(left)) || (right && usedRight.has(right));
    if (sharesPrimer) {
      repeated.push(pair);
      return;
    }
    diverse.push(pair);
    if (left) usedLeft.add(left);
    if (right) usedRight.add(right);
  });
  return [...diverse, ...repeated];
}

export function limitRequestedPairs(pairs, result) {
  if (!Array.isArray(pairs)) return [];
  const ordered = prioritizeDiversePairs(pairs);
  const requested = Number(result?.requested_pair_count);
  return Number.isInteger(requested) && requested > 0
    ? ordered.slice(0, requested)
    : ordered;
}

/**
 * A2/H-A.5: candidate selection identity is decided only at the control layer.
 * - New design run: explicitly initialize the first candidate (the "current
 *   candidate", never a verified recommendation). A re-used pair_id from an
 *   older run is a new entity — no inherited evidence or pinned details.
 * - Same run, selection still present: keep the ID across re-ranking.
 * - Same run, selection missing: clear explicitly and raise a notice; never
 *   silently fall back to the first item or renumber by index.
 */
export function reduceCandidateSelection({
  pairs,
  selectedPairId,
  runId,
  lastInitializedRunId = null,
}) {
  if (!Array.isArray(pairs) || !pairs.length) {
    return {
      selectedPairId: null,
      selectionUnavailable: false,
      lastInitializedRunId,
    };
  }
  if (lastInitializedRunId !== runId) {
    return {
      selectedPairId: pairs[0]?.pair_id ?? null,
      selectionUnavailable: false,
      lastInitializedRunId: runId,
    };
  }
  if (selectedPairId == null) {
    return {
      selectedPairId: null,
      selectionUnavailable: false,
      lastInitializedRunId,
    };
  }
  const stillExists = pairs.some((pair) => pair.pair_id === selectedPairId);
  if (!stillExists) {
    return {
      selectedPairId: null,
      selectionUnavailable: true,
      lastInitializedRunId,
    };
  }
  return { selectedPairId, selectionUnavailable: false, lastInitializedRunId };
}
/**
 * Parse a "min-max" or "min-opt-max" range string into a slot-positional array.
 *
 * NumberRangeInput writes a slot-positional value: a cleared slot stays in
 * place as an empty segment ("-20-27" = min unset, opt 20, max 27). Return
 * `undefined` for an unset slot so `?? default` applies to that slot alone;
 * compacting the array would shift opt into min and max into opt and silently
 * rewrite the Primer3 parameters (W2 review finding #11).
 */
function parseRange(str) {
  const text = String(str ?? "");
  if (text.trim() === "") return [];
  const segments = text.includes("-")
    ? text.split("-")
    : text.split(/[，,\s]+/);
  return segments.map((segment) => {
    const trimmed = String(segment).trim();
    if (trimmed === "") return undefined;
    const value = Number(trimmed);
    return Number.isNaN(value) ? undefined : value;
  });
}

function RegionInputFeedback({ state, t }) {
  if (state.invalid) {
    return (
      <p role="alert" className="text-xs text-destructive">
        {t("design.regionInputError")}
      </p>
    );
  }
  if (state.outOfBounds) {
    return (
      <p role="alert" className="text-xs text-destructive">
        {t("design.regionOutOfBounds", { length: state.templateLength })}
      </p>
    );
  }
  if (!state.regions.length) return null;
  const ranges = regionsToPreview(state.regions);
  return (
    <p className="text-xs text-muted-foreground">
      {t("design.regionInputPreview", { ranges })}
    </p>
  );
}

const UNSAFE_GLOBAL_ARG_SUFFIXES = ["_PATH", "_FILE", "_LIBRARY"];
const TRUE_VALUES = new Set(["1", "true", "yes", "on"]);
const FALSE_VALUES = new Set(["0", "false", "no", "off"]);

/**
 * The design API intentionally rejects path/file/library raw arguments. Keep
 * every other registered global arg available while leaving filesystem-backed
 * configuration on the trusted backend side.
 */
export function isSupportedGlobalArgName(name) {
  return (
    typeof name === "string" &&
    !UNSAFE_GLOBAL_ARG_SUFFIXES.some((suffix) => name.endsWith(suffix))
  );
}

export function getSupportedGlobalParamSections(
  sections = DESIGN_PARAM_SECTIONS,
) {
  return sections
    .filter((section) => section.target === "global_args")
    .map((section) => ({
      ...section,
      params: section.params.filter(([name]) => isSupportedGlobalArgName(name)),
    }))
    .filter((section) => section.params.length > 0);
}

export const SUPPORTED_GLOBAL_PARAM_SECTIONS =
  getSupportedGlobalParamSections();
export const SUPPORTED_GLOBAL_PARAM_COUNT =
  SUPPORTED_GLOBAL_PARAM_SECTIONS.reduce(
    (count, section) => count + section.params.length,
    0,
  );

function buildGlobalParamDefinitions(sections) {
  return new Map(
    sections.flatMap((section) =>
      section.params.map(([name, type]) => [name, { name, type, section }]),
    ),
  );
}

function numericEntryHasWidth(entry, width) {
  const parts = entry.split(/[-,，\s]+/).filter(Boolean);
  return (
    parts.length === width &&
    parts.every((part) => Number.isFinite(Number(part)))
  );
}

function parsedValueMatchesType(type, rawValue, parsed) {
  const text = String(rawValue ?? "").trim();
  const normalizedListText = text
    .replace(/\s*([,，;])\s*/g, "$1")
    .replace(/\s*-\s*/g, "-");

  if (type === "boolean") {
    const normalized = text.toLowerCase();
    return TRUE_VALUES.has(normalized) || FALSE_VALUES.has(normalized);
  }
  if (type === "integer") return Number.isInteger(parsed);
  if (type === "number") return Number.isFinite(parsed);
  if (type === "interval") {
    return (
      numericEntryHasWidth(normalizedListText, 2) &&
      Array.isArray(parsed) &&
      parsed.length === 2 &&
      parsed.every(Number.isFinite)
    );
  }
  if (type === "interval-list" || type === "range-list") {
    const entries =
      type === "range-list"
        ? normalizedListText.split(/[;\s]+/).filter(Boolean)
        : normalizedListText.split(";").filter(Boolean);
    return (
      entries.length > 0 &&
      entries.every((entry) => numericEntryHasWidth(entry, 2)) &&
      Array.isArray(parsed) &&
      parsed.length === entries.length &&
      parsed.every(
        (pair) =>
          Array.isArray(pair) &&
          pair.length === 2 &&
          pair.every(Number.isFinite),
      )
    );
  }
  if (type === "quad-list") {
    const entries = normalizedListText.split(";").filter(Boolean);
    return (
      entries.length > 0 &&
      entries.every((entry) => numericEntryHasWidth(entry, 4)) &&
      Array.isArray(parsed) &&
      parsed.length === entries.length &&
      parsed.every(
        (quad) =>
          Array.isArray(quad) &&
          quad.length === 4 &&
          quad.every(Number.isFinite),
      )
    );
  }
  if (type === "int-list") {
    const entries = normalizedListText.split(/[-,，\s]+/).filter(Boolean);
    return (
      entries.length > 0 &&
      entries.every((entry) => Number.isFinite(Number(entry))) &&
      Array.isArray(parsed) &&
      parsed.length === entries.length &&
      parsed.every(Number.isFinite)
    );
  }
  if (type === "json-object") {
    return (
      parsed != null && typeof parsed === "object" && !Array.isArray(parsed)
    );
  }
  return parsed !== undefined;
}

/**
 * Convert registered raw form values into Primer3 global_args without letting
 * malformed structured/JSON input throw out of the submit handler.
 */
export function parseAdvancedGlobalArgs(
  rawArgs,
  sections = SUPPORTED_GLOBAL_PARAM_SECTIONS,
) {
  const values = {};
  const errors = [];
  if (rawArgs == null) return { values, errors };
  if (typeof rawArgs !== "object" || Array.isArray(rawArgs)) {
    return {
      values,
      errors: [{ key: "global_args", reason: "Expected an object" }],
    };
  }

  const definitions = buildGlobalParamDefinitions(sections);
  for (const [key, rawValue] of Object.entries(rawArgs)) {
    const isBlank =
      rawValue == null ||
      (typeof rawValue === "string" && rawValue.trim() === "");
    if (isBlank) continue;

    const definition = definitions.get(key);
    if (!definition) {
      errors.push({ key, reason: "Unsupported parameter" });
      continue;
    }

    try {
      const parsed =
        definition.type === "json-object" &&
        rawValue &&
        typeof rawValue === "object" &&
        !Array.isArray(rawValue)
          ? rawValue
          : definition.type === "integer" || definition.type === "number"
            ? Number(String(rawValue).trim())
            : parsePrimer3Value(definition.type, rawValue);
      if (!parsedValueMatchesType(definition.type, rawValue, parsed)) {
        errors.push({ key, reason: "Invalid " + definition.type + " value" });
        continue;
      }
      values[key] = parsed;
    } catch (error) {
      errors.push({
        key,
        reason: error instanceof Error ? error.message : String(error),
      });
    }
  }

  return { values, errors };
}

/**
 * Primer design page — two-panel layout: form (left) + results (right).
 */
const EMPTY_PAIRS = [];

const DESIGN_DRAFT_DEFAULTS = {
  genome_id: "",
  sequence_id: "",
  sequence_name: "",
  coordinate_mode: false,
  coordinate_seqid: "",
  coordinate_position: "",
  coordinate_custom_range: false,
  coordinate_interval_start: "",
  coordinate_interval_end: "",
  coordinate_upstream: 500,
  coordinate_downstream: 500,
  task_mode: "pick_pcr_primers",
  primer_type: "pair",
  num_return: 3,
  primer_size: "18-20-27",
  primer_tm: "56-60-64",
  primer_gc: "30-70",
  product_size: "80-400",
  included_regions: "",
  target_regions: "",
  excluded_regions: "",
  auto_optimize: false,
  explain_results: false,
  screen_specificity: false,
  specificity_max_mismatches: 2,
  specificity_prefilter_min_primer3_score: 60,
  specificity_prefilter_min_validation_score: 60,
  specificity_candidate_multiplier: 10,
  specificity_candidate_cap: 200,
  boundary_protection: false,
  prefer_terminal_gc: false,
  global_args: {},
};

// The loaded-segment claim lives next to the design draft so a refresh can
// restore it. See "coordinate claim invariant" inside PrimerDesignPage.
export const LOADED_SEGMENT_STORAGE_KEY = "primer3-design-loaded-segment-v1";

/**
 * Content fingerprint of a template (two seeded FNV-1a passes, length-prefixed).
 *
 * The coordinate claim below is restored across a refresh only when the bytes
 * that come back from IndexedDB fingerprint to the extracted template. A plain
 * length check would accept a same-length but different sequence and silently
 * shift every genomic coordinate, so a content check is required. This is a
 * session-local identity check (never a scientific or cryptographic claim).
 */
export function sequenceFingerprint(text) {
  const value = String(text ?? "");
  let primary = 0x811c9dc5;
  let secondary = 0x9e3779b9;
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    primary = Math.imul(primary ^ code, 0x01000193) >>> 0;
    secondary = Math.imul(secondary ^ code, 0x85ebca6b) >>> 0;
  }
  return `${value.length}:${primary.toString(36)}.${secondary.toString(36)}`;
}

function parseCoordinateInteger(value) {
  if (value == null || value === "") return null;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

export function resolveCoordinateSelection({
  customRange = false,
  position,
  upstream,
  downstream,
  intervalStart,
  intervalEnd,
} = {}) {
  const requestedPosition = parseCoordinateInteger(position);
  const hasPosition = position != null && position !== "";
  if (customRange) {
    const start = parseCoordinateInteger(intervalStart);
    const end = parseCoordinateInteger(intervalEnd);
    if (
      start == null ||
      end == null ||
      start < 1 ||
      end < start ||
      (hasPosition && requestedPosition == null)
    )
      return null;
    const resolvedPosition =
      requestedPosition == null
        ? Math.floor((start + end) / 2)
        : requestedPosition;
    if (resolvedPosition < start || resolvedPosition > end) return null;
    return {
      position: resolvedPosition,
      start,
      end,
      upstream: resolvedPosition - start,
      downstream: end - resolvedPosition,
      customRange: true,
    };
  }

  const resolvedUpstream = parseCoordinateInteger(upstream);
  const resolvedDownstream = parseCoordinateInteger(downstream);
  if (
    requestedPosition == null ||
    requestedPosition < 1 ||
    resolvedUpstream == null ||
    resolvedDownstream == null ||
    resolvedUpstream < 0 ||
    resolvedDownstream < 0
  )
    return null;
  return {
    position: requestedPosition,
    start: Math.max(1, requestedPosition - resolvedUpstream),
    end: requestedPosition + resolvedDownstream,
    upstream: resolvedUpstream,
    downstream: resolvedDownstream,
    customRange: false,
  };
}

export function getContextWindowRegion(
  position,
  windowSize = GENOME_CONTEXT_WINDOW_SIZES[0],
) {
  const resolvedPosition = parseCoordinateInteger(position);
  const requestedSize = parseCoordinateInteger(windowSize);
  const size = GENOME_CONTEXT_WINDOW_SIZES.includes(requestedSize)
    ? requestedSize
    : GENOME_CONTEXT_WINDOW_SIZES[0];
  if (resolvedPosition == null || resolvedPosition < 1) return null;
  const upstream = Math.floor((size - 1) / 2);
  const downstream = size - upstream - 1;
  return {
    start: Math.max(1, resolvedPosition - upstream),
    end: resolvedPosition + downstream,
  };
}

export function mapContextFeatures(features, contextStart, contextLength) {
  const length = Number(contextLength);
  if (!Number.isFinite(length) || length <= 0) return [];
  const windowStart = Number(contextStart) || 0;
  return (Array.isArray(features) ? features : [])
    .map((feature, index) => {
      const type = String(feature.type || "").toLowerCase();
      // Feature API range filtering keeps canonical 1-based inclusive bounds.
      // Preserve their full relative span before clipping only the SVG display.
      const rawStart = Number(feature.start) || 0;
      const rawEnd = Number(feature.end) || rawStart + 1;
      const fullStart = rawStart - 1 - windowStart;
      const fullEnd = rawEnd - windowStart;
      return {
        ...feature,
        start: Math.max(0, fullStart),
        end: Math.min(length, fullEnd),
        full_start: fullStart,
        full_end: fullEnd,
        label:
          feature.feature_id ||
          feature.attributes?.Name ||
          feature.attributes?.gene ||
          feature.attributes?.transcript_id ||
          feature.type ||
          "feature",
        feature_id: feature.feature_id || "context-feature-" + index,
        _type: type,
      };
    })
    .filter((feature) => feature.full_end > 0 && feature.full_start < length);
}

export const DESIGN_RESULT_STORAGE_KEY = "primer3-design-result-v1";

/**
 * Keep result hydration tolerant of malformed or older localStorage values.
 * The latest completed result is retained while a new design is running, so a
 * refresh during an in-flight request cannot erase the last result.
 */
export function normalizeDesignResultState(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return { result: null, specificityJobId: null };
  }
  const result =
    value.result &&
    typeof value.result === "object" &&
    !Array.isArray(value.result)
      ? value.result
      : null;
  const specificityJobId =
    typeof value.specificityJobId === "string" && value.specificityJobId
      ? value.specificityJobId
      : typeof result?.specificity_job_id === "string"
        ? result.specificity_job_id
        : null;
  return { result, specificityJobId };
}

export function getDesignProgressState({
  designPending = false,
  localSpecificityPending = false,
  specificityPending = false,
  specificityJob,
} = {}) {
  if (designPending) return "designing";
  if (localSpecificityPending) return "local_specificity";
  if (!specificityPending) return null;
  return specificityJob?.status === "running"
    ? "specificity_running"
    : "specificity_queued";
}

function normalizeProgressPercent(job) {
  const rawPercent = job?.progress?.percent;
  if (rawPercent == null || rawPercent === "") return null;
  const percent = Number(rawPercent);
  return Number.isFinite(percent) ? Math.max(0, Math.min(100, percent)) : null;
}

export function DesignProgressNotice({
  designPending = false,
  localSpecificityPending = false,
  specificityPending = false,
  specificityJob = null,
}) {
  const t = useT();
  const state = getDesignProgressState({
    designPending,
    localSpecificityPending,
    specificityPending,
    specificityJob,
  });
  if (!state) return null;

  if (state === "designing") {
    return (
      <StatusMessage type="info" title={t("design.designing")}>
        <div className="space-y-2">
          <p>{t("design.designingHint")}</p>
          <div className="flex items-center gap-2">
            <Loader2
              className="h-3.5 w-3.5 shrink-0 animate-spin"
              aria-hidden="true"
            />
            <ProgressBar
              value={null}
              label={t("design.designProgressLabel")}
              className="flex-1"
            />
          </div>
        </div>
      </StatusMessage>
    );
  }

  if (state === "local_specificity") {
    return (
      <StatusMessage type="info" title={t("design.screenSpecificity")}>
        <div className="space-y-2">
          <p>{t("design.specificityLocalRunning")}</p>
          <div className="flex items-center gap-2">
            <Loader2
              className="h-3.5 w-3.5 shrink-0 animate-spin"
              aria-hidden="true"
            />
            <ProgressBar
              value={null}
              label={t("design.specificityProgressLabel")}
              className="flex-1"
            />
          </div>
        </div>
      </StatusMessage>
    );
  }

  const percent = normalizeProgressPercent(specificityJob);
  const progressMessage = String(
    specificityJob?.progress?.message || "",
  ).trim();
  const queuePosition = Number(specificityJob?.queue_position);
  return (
    <StatusMessage type="info" title={t("design.specificityGenomeTitle")}>
      <div className="space-y-2">
        <p>
          {state === "specificity_queued"
            ? t("design.specificityGenomeStarted")
            : t("design.specificityGenomeRunning")}
        </p>
        {progressMessage && (
          <p className="text-xs text-muted-foreground">{progressMessage}</p>
        )}
        <div className="flex items-center gap-2">
          {state === "specificity_queued" && !specificityJob ? (
            <Loader2
              className="h-3.5 w-3.5 shrink-0 animate-spin"
              aria-hidden="true"
            />
          ) : null}
          <ProgressBar
            value={percent}
            label={t("design.specificityProgressLabel")}
            className="flex-1"
          />
          {percent != null && (
            <span className="w-10 text-right text-xs font-medium text-muted-foreground">
              {Math.round(percent)}%
            </span>
          )}
        </div>
        {percent == null && !progressMessage && (
          <p className="text-xs text-muted-foreground">
            {t("design.specificityProgressUnknown")}
          </p>
        )}
        {state === "specificity_queued" &&
          Number.isSafeInteger(queuePosition) &&
          queuePosition > 0 && (
            <p className="text-xs text-muted-foreground">
              {t("design.specificityQueuePosition", {
                position: queuePosition,
              })}
            </p>
          )}
      </div>
    </StatusMessage>
  );
}

export function mergeBowtieReports(pairs, bowtieResult) {
  return mergeSpecificityReports(pairs, {
    ...bowtieResult,
    engine: "Bowtie 1",
  });
}

function defaultTemplateName() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `Template ${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

/**
 * Native <dialog> name prompt for the "save as template" journey. The caller
 * owns the mutation and the resulting status message.
 */
function SaveTemplateDialog({ open, onSave, onCancel, saving, t }) {
  const dialogRef = useRef(null);
  const [name, setName] = useState("");
  const [error, setError] = useState(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setName(defaultTemplateName());
      setError(null);
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    } else if (!open && (dialog.open || dialog.hasAttribute("open"))) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [open]);

  const submit = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setError(t("template.nameRequired"));
      return;
    }
    setError(null);
    await onSave(trimmed);
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="save-template-title"
      onCancel={(event) => {
        event.preventDefault();
        onCancel?.();
      }}
      className="fixed left-1/2 top-1/2 m-0 w-[min(92vw,420px)] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-background p-0 text-foreground shadow-xl backdrop:bg-slate-950/25"
    >
      <div className="space-y-4 p-5">
        <h2 id="save-template-title" className="text-base font-semibold">
          {t("template.saveTitle")}
        </h2>
        <FormField label={t("template.nameLabel")}>
          <Input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={t("template.namePlaceholder")}
          />
        </FormField>
        {error && (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>
            {t("template.cancel")}
          </Button>
          <Button type="button" onClick={submit} disabled={saving}>
            {t("template.save")}
          </Button>
        </div>
      </div>
    </dialog>
  );
}

export default function PrimerDesignPage({
  initialSequence = "",
  onSequenceChange,
}) {
  const t = useT();
  const [storedDraft, , { clear: clearStoredDraft, persist: persistDraft }] =
    useDebouncedStorage("primer3-design-draft-v1", DESIGN_DRAFT_DEFAULTS);
  // Last successful extraction, persisted so a refresh can re-adopt the claim
  // only when the restored template bytes still match. See the coordinate claim
  // invariant below its consumers.
  const [loadedSegment, setLoadedSegment] = useDebouncedStorage(
    LOADED_SEGMENT_STORAGE_KEY,
    null,
  );
  const [
    storedDesignResult,
    ,
    { clear: clearStoredDesignResult, persist: persistDesignResult },
  ] = useDebouncedStorage(DESIGN_RESULT_STORAGE_KEY, {
    result: null,
    specificityJobId: null,
  });
  const persistedDesignState = normalizeDesignResultState(storedDesignResult);
  const { language } = useI18n();
  const fileRef = useRef(null);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [status, setStatus] = useState(null);
  const [result, setResult] = useState(() => persistedDesignState.result);
  const [designRunId, setDesignRunId] = useState(
    () => persistedDesignState.result?.design_run_id || null,
  );
  const [selectedPairId, setSelectedPairId] = useState(null);
  const [selectionUnavailable, setSelectionUnavailable] = useState(false);
  const lastInitializedRunRef = useRef(null);
  const [repeatDemand, setRepeatDemand] = useState(false);
  const resultsRef = useRef(null);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [saveTemplateOpen, setSaveTemplateOpen] = useState(false);

  useEffect(() => {
    if (!result) return undefined;
    const frame = requestAnimationFrame(() =>
      resultsRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      }),
    );
    return () => cancelAnimationFrame(frame);
  }, [result]);

  const { data: genomes = [] } = useGenomes();
  const designMutation = useDesignPrimers();
  const designSubmissionInFlightRef = useRef(false);
  const saveTemplateMutation = useSaveTemplate();
  const specificityMutation = useLocalPairSpecificity();
  const [specificityJobId, setSpecificityJobId] = useState(
    () => persistedDesignState.specificityJobId,
  );
  const { data: specificityJob } = useJob(specificityJobId);
  const liveSpecificity = specificityJob?.result || specificityJob?.output;
  const activeSpecificityForDesign =
    specificityJobId && result?.specificity_job_id === specificityJobId
      ? liveSpecificity
      : null;
  const persistedSpecificity =
    result?.specificity &&
    (Array.isArray(result.specificity.reports) ||
      Array.isArray(result.specificity.results))
      ? result.specificity
      : null;
  const specificityResult = activeSpecificityForDesign || persistedSpecificity;
  const liveEngineResults = Array.isArray(specificityResult?.results)
    ? specificityResult.results
    : [];
  const liveBowtie =
    liveEngineResults.find((item) => item.engine === "Bowtie 1") ||
    (specificityResult?.engine === "Bowtie 1" ? specificityResult : null);
  const liveBlast =
    liveEngineResults.find((item) => item.engine === "NCBI BLAST+") ||
    (specificityResult?.engine === "NCBI BLAST+" ? specificityResult : null);
  const hasSpecificityReports = Boolean(
    Array.isArray(specificityResult?.reports) ||
    liveEngineResults.some((item) => Array.isArray(item?.reports)),
  );
  const displayedResult = useMemo(() => {
    if (!result || !specificityResult || !hasSpecificityReports) return result;
    const candidatePairs = getSpecificityCandidates(result);
    const mergedPairs = Array.isArray(specificityResult.results)
      ? mergeCombinedSpecificityReports(candidatePairs, specificityResult)
      : mergeSpecificityReports(candidatePairs, specificityResult);
    const visiblePairs = limitRequestedPairs(mergedPairs, result);
    const specificityReportWarning =
      mergedPairs.reportWarning || result.specificity_report_warning || null;
    const specificityErrors = specificityResult.errors || {};
    const specificityReportError = Object.values(specificityErrors)
      .filter(Boolean)
      .join("; ");
    return {
      ...result,
      pairs: visiblePairs,
      specificity: specificityResult,
      specificity_report_warning: specificityReportWarning,
      ...(activeSpecificityForDesign
        ? {
            specificity_status:
              specificityJob?.status || result.specificity_status,
            specificity_error:
              specificityJob?.error ||
              specificityReportError ||
              result.specificity_error,
            specificity_engine:
              specificityResult.engine || result.specificity_engine,
            bowtie_status: liveBowtie
              ? specificityJob?.status
              : specificityErrors.bowtie
                ? "failed"
                : result.bowtie_status,
            bowtie_scope: liveBowtie?.scope || result.bowtie_scope,
            bowtie_summary: liveBowtie?.summary || result.bowtie_summary,
            bowtie_error:
              specificityJob?.error ||
              specificityErrors.bowtie ||
              result.bowtie_error,
            blast_status: liveBlast
              ? specificityJob?.status
              : specificityErrors.blast
                ? "failed"
                : result.blast_status,
            blast_scope:
              liveBlast?.scope ||
              (liveBlast ? "whole_genome" : result.blast_scope),
            blast_summary: liveBlast?.summary || result.blast_summary,
            blast_error:
              specificityJob?.error ||
              specificityErrors.blast ||
              result.blast_error,
          }
        : {}),
    };
  }, [
    result,
    specificityResult,
    hasSpecificityReports,
    activeSpecificityForDesign,
    specificityJob?.status,
    specificityJob?.error,
    liveBowtie,
    liveBlast,
  ]);
  const specificityPending = Boolean(
    specificityJobId &&
    result?.specificity_job_id === specificityJobId &&
    (!specificityJob ||
      ![
        "completed",
        "succeeded",
        "failed",
        "cancelled",
        "interrupted",
      ].includes(specificityJob.status)),
  );
  const visibleResult = displayedResult;
  useEffect(() => {
    // Only replace the durable snapshot after a result exists. This keeps the
    // last completed design available if the user refreshes mid-request.
    if (!result) return;
    persistDesignResult({ result, specificityJobId });
  }, [result, specificityJobId, persistDesignResult]);

  useEffect(() => {
    const next = reduceCandidateSelection({
      pairs: visibleResult?.pairs,
      selectedPairId,
      runId: designRunId,
      lastInitializedRunId: lastInitializedRunRef.current,
    });
    lastInitializedRunRef.current = next.lastInitializedRunId;
    setSelectedPairId(next.selectedPairId);
    setSelectionUnavailable(next.selectionUnavailable);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleResult?.job_id, visibleResult?.pairs, designRunId]);

  const { register, handleSubmit, control, setValue, watch, reset } = useForm({
    defaultValues: {
      ...DESIGN_DRAFT_DEFAULTS,
      ...storedDraft,
      sequence: initialSequence || storedDraft.sequence || "",
    },
  });

  useEffect(() => {
    const subscription = watch((values) => {
      const draft = { ...values };
      // The active sequence has an IndexedDB owner in App; keeping it out of
      // this localStorage snapshot avoids serializing large FASTA text here.
      delete draft.sequence;
      persistDraft(draft);
    });
    return () => subscription.unsubscribe();
  }, [watch, persistDraft]);

  const sequence = watch("sequence");
  // 序列预览展开（只读，带行号；与门户「代码预览」同一视觉语言）
  const [showSequencePreview, setShowSequencePreview] = useState(false);
  const sequenceId = watch("sequence_id");
  const sequenceName = watch("sequence_name");
  const selectedGenomeId = watch("genome_id");
  const coordinateMode = watch("coordinate_mode");
  const coordinateSeqid = watch("coordinate_seqid");
  const coordinatePosition = watch("coordinate_position");
  const coordinateCustomRange = watch("coordinate_custom_range");
  const coordinateIntervalStart = watch("coordinate_interval_start");
  const coordinateIntervalEnd = watch("coordinate_interval_end");
  const coordinateUpstream = watch("coordinate_upstream");
  const coordinateDownstream = watch("coordinate_downstream");
  const includedRegionsText = watch("included_regions");
  const targetRegionsText = watch("target_regions");
  const excludedRegionsText = watch("excluded_regions");
  const regionTemplateLength = useMemo(() => {
    const validation = validateSequenceText(sequence);
    return validation.ok ? validation.sequence.length : null;
  }, [sequence]);
  const globalArgs = watch("global_args");
  const activeGlobalArgCount = useMemo(() => {
    if (!globalArgs || typeof globalArgs !== "object") return 0;
    return Object.values(globalArgs).filter((v) => v !== "" && v != null)
      .length;
  }, [globalArgs]);
  const activeGlobalArgNames = useMemo(() => {
    if (!globalArgs || typeof globalArgs !== "object") return [];
    return Object.entries(globalArgs)
      .filter(([, v]) => v !== "" && v != null)
      .map(([k]) => k)
      .slice(0, 3);
  }, [globalArgs]);
  const regionInputs = useMemo(
    () => ({
      included: parseRegions(includedRegionsText, regionTemplateLength),
      target: parseRegions(targetRegionsText, regionTemplateLength),
      excluded: parseRegions(excludedRegionsText, regionTemplateLength),
    }),
    [
      includedRegionsText,
      targetRegionsText,
      excludedRegionsText,
      regionTemplateLength,
    ],
  );
  const designRegions = useMemo(
    () => ({
      included:
        regionInputs.included.invalid || regionInputs.included.outOfBounds
          ? []
          : regionInputs.included.regions,
      target:
        regionInputs.target.invalid || regionInputs.target.outOfBounds
          ? []
          : regionInputs.target.regions,
      excluded:
        regionInputs.excluded.invalid || regionInputs.excluded.outOfBounds
          ? []
          : regionInputs.excluded.regions,
    }),
    [regionInputs],
  );
  const coordinateSelection = useMemo(
    () =>
      resolveCoordinateSelection({
        customRange: coordinateCustomRange,
        position: coordinatePosition,
        upstream: coordinateUpstream,
        downstream: coordinateDownstream,
        intervalStart: coordinateIntervalStart,
        intervalEnd: coordinateIntervalEnd,
      }),
    [
      coordinateCustomRange,
      coordinatePosition,
      coordinateUpstream,
      coordinateDownstream,
      coordinateIntervalStart,
      coordinateIntervalEnd,
    ],
  );
  const coordinateRangeInvalid = Boolean(
    coordinateCustomRange &&
    coordinateIntervalStart != null &&
    coordinateIntervalStart !== "" &&
    coordinateIntervalEnd != null &&
    coordinateIntervalEnd !== "" &&
    !coordinateSelection,
  );
  const { data: selectedGenome } = useGenome(selectedGenomeId);
  const hasRepeatAnnotation = genomeHasRepeatAnnotation(selectedGenome);
  const referenceGenomeOptions = useMemo(
    () =>
      genomes
        .filter((genome) => genome.indexed)
        .map((genome) => ({
          value: genome.genome_id,
          label: genome.name || genome.genome_id,
        })),
    [genomes],
  );
  const chromosomeOptions = useMemo(
    () =>
      (selectedGenome?.seqids || []).map((seqid) => ({
        value: seqid,
        label: seqid,
      })),
    [selectedGenome?.seqids],
  );
  // Older saved drafts used a display name instead of the content-addressed
  // genome ID. The API resolves it once; persist the returned canonical ID so
  // later design and specificity actions cannot submit the stale alias.
  useEffect(() => {
    const canonicalGenomeId = selectedGenome?.genome_id;
    if (canonicalGenomeId && canonicalGenomeId !== selectedGenomeId) {
      setValue("genome_id", canonicalGenomeId);
    }
  }, [selectedGenome?.genome_id, selectedGenomeId, setValue]);
  const [featureRegion, setFeatureRegion] = useState(null);
  const [contextRequest, setContextRequest] = useState(null);
  const [contextWindowSize, setContextWindowSize] = useState(
    GENOME_CONTEXT_WINDOW_SIZES[0],
  );
  const [contextFeaturePage, setContextFeaturePage] = useState(1);
  const [contextRepeatPage, setContextRepeatPage] = useState(1);
  // P2-g: one records-per-page setting for the whole window, applied to the
  // reference annotations and the TE overlay alike. Changing it resets both
  // tracks to page 1: page 3 of 500 and page 3 of 100 are different records, so
  // keeping the page number would silently move the user elsewhere. The size
  // itself survives a scope change, like the window size does.
  const [contextFeaturePageSize, setContextFeaturePageSize] = useState(
    GENOME_CONTEXT_PAGE_SIZES[GENOME_CONTEXT_PAGE_SIZES.length - 1],
  );
  function changeContextFeaturePageSize(nextSize) {
    setContextFeaturePageSize(nextSize);
    resetContextPaging();
  }
  // P2-i: the type filter is part of the query identity, so any change to it
  // starts again at page 1 instead of keeping a page number that now means a
  // different slice of the window. Repeat stays a track: this filter never
  // lists or sets it.
  const [contextFeatureType, setContextFeatureType] = useState(null);
  function changeContextFeatureType(nextType) {
    setContextFeatureType(nextType || null);
    resetContextPaging();
  }
  function resetContextPaging() {
    setContextFeaturePage(1);
    setContextRepeatPage(1);
  }
  // P2-e: the selected gene model is an identity owned here, not derived from
  // the current page — otherwise flipping a page silently re-points it at
  // whichever model the new page happens to carry first. A scope change
  // (genome / seqid / window) starts a new window and clears it with the page.
  const [selectedContextAnnotationId, setSelectedContextAnnotationId] =
    useState(null);
  // ----- coordinate claim invariant (W2 #12, V11-ND-1/2/3) ------------------
  // A submit payload may advertise `coordinate_seqid` ONLY when the template in
  // the editor really is the genomic segment that `coordinate_offset` (0-based)
  // and `coordinate_start`/`coordinate_end` (1-based inclusive) describe. If it
  // cannot, the payload must claim no chromosome coordinate system at all:
  // `coordinate_seqid`/`coordinate_start`/`coordinate_end` are null and
  // `coordinate_offset` is 0. A stale claim silently shifts every displayed
  // genomic coordinate, so the claim is *derived*, never assumed.
  //
  // `loadedSegment` is the claim recorded by the last successful extraction
  // (genome + seqid + 0-based [start, end) + 1-based extraction position +
  // content fingerprint). It is accepted only while every part still matches the
  // live state:
  //   * the editor bytes fingerprint to the extracted template, so an IndexedDB
  //     refresh matches while typing / FASTA upload / example / reset does not;
  //   * coordinate mode is on with the same seqid;
  //   * the selected reference genome is still the one the segment came from.
  // Deriving the validity — instead of eagerly clearing the offset in every
  // replacement path — is what closes V11-ND-1/ND-2: no path can forget to
  // release, and a genuine remount still restores the claim because the restored
  // bytes are byte-identical. The interval fields are driven by the loaded
  // segment too (V11-ND-3), so offset/start/end/position always describe one
  // segment: offset = 0-based start, start = offset + 1, end = offset + length.
  const sequenceFingerprintValue = useMemo(
    () => sequenceFingerprint(sequence || ""),
    [sequence],
  );
  const loadedSegmentActive = Boolean(
    loadedSegment &&
    loadedSegment.fingerprint &&
    loadedSegment.fingerprint === sequenceFingerprintValue &&
    coordinateMode &&
    coordinateSeqid &&
    selectedGenomeId &&
    loadedSegment.seqid === coordinateSeqid &&
    loadedSegment.genomeId === selectedGenomeId,
  );
  const coordinateOffset = loadedSegmentActive
    ? Number(loadedSegment.start) || 0
    : 0;
  const coordinateClaim = loadedSegmentActive
    ? {
        coordinate_seqid: loadedSegment.seqid,
        coordinate_offset: coordinateOffset,
        coordinate_start: coordinateOffset + 1,
        coordinate_end:
          Number(loadedSegment.end) ||
          coordinateOffset + (Number(loadedSegment.length) || 0),
        coordinate_position: Number.isFinite(Number(loadedSegment.position))
          ? Number(loadedSegment.position)
          : null,
      }
    : {
        coordinate_seqid: null,
        coordinate_offset: 0,
        coordinate_start: null,
        coordinate_end: null,
        coordinate_position: null,
      };

  useEffect(() => {
    if (!coordinateMode || !selectedGenomeId || !coordinateSeqid) {
      // No coordinate system: a genomic offset cannot be interpreted.
      setFeatureRegion(null);
      setContextRequest(null);
      return undefined;
    }
    setFeatureRegion(null);
    setContextRequest(null);
    // A seqid/genome change is intentionally NOT released here: it is already
    // rejected by `loadedSegmentActive` above, and a temporarily unresolvable
    // selection (mid-edit interval) must not discard the loaded segment either.
    if (!coordinateSelection) return undefined;
    const timer = setTimeout(() => {
      setFeatureRegion({
        start: coordinateSelection.start,
        end: coordinateSelection.end,
      });
      setContextRequest({
        seqid: coordinateSeqid,
        position: coordinateSelection.position,
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [coordinateMode, selectedGenomeId, coordinateSeqid, coordinateSelection]);

  const { data: featureData, isFetching: featureDataLoading } =
    useGenomeFeatures(selectedGenomeId, {
      page: 1,
      pageSize: 100,
      featureType: "cds",
      seqid: coordinateSeqid,
      start: featureRegion?.start,
      end: featureRegion?.end,
      enabled: Boolean(featureRegion),
    });
  const contextRegion = useMemo(() => {
    if (!contextRequest) return null;
    return getContextWindowRegion(contextRequest.position, contextWindowSize);
  }, [contextRequest, contextWindowSize]);
  // P2-d: the page belongs to one window. A different genome, chromosome or
  // window starts again at page 1 so a page number from a denser window can
  // never be read as this window's page identity.
  // P2-e: the annotation selection is window-scoped as well. It survives paging
  // inside one window, but a selection ID belonging to another genome or window
  // is not a valid identity here, so it is released instead of kept as a ghost.
  // P2-f: the TE / repeat page is window-scoped for the same reason. P2-i: the
  // type filter is window-scoped too — a different chromosome carries different
  // types, so keeping a type from the previous window would offer a filter the
  // new window cannot satisfy.
  useEffect(() => {
    setContextFeaturePage(1);
    setContextRepeatPage(1);
    setSelectedContextAnnotationId(null);
    setContextFeatureType(null);
  }, [
    selectedGenomeId,
    contextRequest?.seqid,
    contextRequest?.position,
    contextWindowSize,
  ]);
  const { data: contextData, isFetching: contextLoading } =
    useGenomeRegionWindow(selectedGenomeId, {
      seqid: contextRequest?.seqid,
      position: contextRequest?.position,
      windowSize: contextWindowSize,
      enabled: Boolean(contextRegion && selectedGenome?.indexed),
    });
  // P2-i: the catalog is per sequence and per track; by contract it counts the
  // whole selection, so it is fetched once per scope rather than per page. It
  // is declared before the feature pages because P2-j puts its revision in
  // their query identity.
  const { data: contextFeatureTypes, isFetching: contextFeatureTypesLoading } =
    useGenomeFeatureTypes(selectedGenomeId, {
      seqid: contextRequest?.seqid,
      track: "reference",
      enabled: Boolean(contextRequest?.seqid && selectedGenome?.indexed),
    });
  // P2-j: the catalog's revision is the annotation snapshot the type filter was
  // chosen from. It joins the query identity of the feature pages on this track,
  // so a re-published annotation refetches the rows instead of pairing them
  // with a type list from the previous store. The repeat track is a different
  // store with its own revision, so it is not covered by the reference one.
  const contextAnnotationRevision =
    contextFeatureTypes?.annotation_revision || null;
  // The context panel keeps its own hover/pinned detail, which is a snapshot of
  // one feature. It has to be released when the thing that snapshot describes
  // stops existing, and the window coordinates do not say that on their own: a
  // second genome and a re-published annotation of the same genome both serve
  // the same coordinates from a different store. So the panel is handed the
  // identity of its scope — genome id, never the name, which two genomes may
  // share — and releases the snapshot when it changes. Paging and clicking
  // inside one scope leave it alone.
  const genomeContextScopeKey = JSON.stringify([
    selectedGenomeId || null,
    contextAnnotationRevision || null,
  ]);
  const {
    data: contextFeatureData,
    isFetching: contextFeatureDataLoading,
    error: contextFeatureError,
  } = useGenomeFeatures(selectedGenomeId, {
    page: contextFeaturePage,
    pageSize: contextFeaturePageSize,
    featureType: contextFeatureType,
    track: "reference",
    includeAncestors: true,
    seqid: contextRequest?.seqid,
    start: contextRegion?.start,
    end: contextRegion?.end,
    revision: contextAnnotationRevision,
    enabled: Boolean(contextRegion && selectedGenome?.indexed),
  });

  const {
    data: repeatFeatureData,
    isFetching: repeatFeatureLoading,
    error: repeatFeatureError,
  } = useGenomeFeatures(selectedGenomeId, {
    page: contextRepeatPage,
    pageSize: contextFeaturePageSize,
    track: "repeat",
    seqid: contextRequest?.seqid,
    start: contextRegion?.start,
    end: contextRegion?.end,
    // B2/C08: detailed repeat data is fetched only when a consumer needs it
    // (track visible or detail list open). The risk summary stays honest —
    // without a fetch the UI reports "not loaded", never "no repeat risk".
    enabled: Boolean(
      contextRegion &&
      selectedGenome?.indexed &&
      hasRepeatAnnotation &&
      repeatDemand,
    ),
  });

  // P2-f: the repeat track pages exactly like the reference annotations. The TE
  // track has no ancestor closure, so the drawn count is items.length; the
  // window total and page count still come from the server.
  const repeatFeatureSummary = useMemo(() => {
    const data = repeatFeatureData;
    const reportedPage = Math.max(1, Number(data?.page) || 1);
    return {
      page: reportedPage,
      totalPages: Math.max(0, Number(data?.total_pages) || 0),
      total: Math.max(0, Number(data?.total) || 0),
      loaded: Array.isArray(data?.items) ? data.items.length : 0,
      partial: Boolean(data?.has_more) || reportedPage > 1,
    };
  }, [repeatFeatureData]);

  const contextFeatureSummary = useMemo(() => {
    const data = contextFeatureData;
    const ancestorsIncluded = Math.max(
      0,
      Number(data?.annotation_context?.ancestors_included) || 0,
    );
    const itemCount = Array.isArray(data?.items) ? data.items.length : 0;
    const totalPages = Math.max(0, Number(data?.total_pages) || 0);
    const reportedPage = Math.max(1, Number(data?.page) || 1);
    return {
      page: reportedPage,
      totalPages,
      total: Math.max(0, Number(data?.total) || 0),
      // A page may hold more records than its page_size once the ancestor
      // closure is appended, so the drawn primary count is items minus the
      // ancestors the server itself reported.
      loadedPrimary: Math.max(0, itemCount - ancestorsIncluded),
      ancestorsIncluded,
      unresolvedParentIds: Array.isArray(
        data?.annotation_context?.unresolved_parent_ids,
      )
        ? data.annotation_context.unresolved_parent_ids
        : [],
      // "Partial" means the drawn set is not the whole window: another page
      // exists, or the user is looking at a page after the first.
      partial: Boolean(data?.has_more) || reportedPage > 1,
    };
  }, [contextFeatureData]);
  const contextFeatures = useMemo(
    () =>
      mapContextFeatures(
        contextFeatureData?.items,
        contextData?.start,
        contextData?.length,
      ),
    [contextFeatureData?.items, contextData?.length, contextData?.start],
  );
  const repeatFeatures = useMemo(
    () =>
      hasRepeatAnnotation
        ? mapContextFeatures(
            repeatFeatureData?.items,
            contextData?.start,
            contextData?.length,
          )
        : [],
    [
      hasRepeatAnnotation,
      repeatFeatureData?.items,
      contextData?.length,
      contextData?.start,
    ],
  );

  const coordinateMutation = useGenomeRegion();
  const uploadGenomeMutation = useUploadGenome();
  const supportingFilesMutation = useUploadGenomeSupportingFiles();
  const deleteGenomeMutation = useDeleteGenome();
  const [indexJobId, setIndexJobId] = useState(null);
  const { data: indexJob } = useJob(indexJobId);
  const cancelJobMutation = useCancelJob();
  const [referenceUploadProgress, setReferenceUploadProgress] = useState(null);
  const referenceUploadAbortRef = useRef(null);
  const referenceUploadGenerationRef = useRef(0);
  const [annotationFile, setAnnotationFile] = useState(null);
  const [repeatAnnotationFile, setRepeatAnnotationFile] = useState(null);
  const [faiFile, setFaiFile] = useState(null);

  useEffect(
    () => () => {
      referenceUploadGenerationRef.current += 1;
      referenceUploadAbortRef.current?.abort();
    },
    [],
  );

  useEffect(() => {
    const seqids = selectedGenome?.seqids || [];
    if (selectedGenomeId && seqids.length > 0 && !coordinateSeqid)
      setValue("coordinate_seqid", seqids[0]);
  }, [selectedGenomeId, selectedGenome?.seqids, coordinateSeqid, setValue]);

  useEffect(() => {
    if (indexJob?.status === "completed" || indexJob?.status === "succeeded") {
      const finalizedGenomeId = indexJob.result?.genome_id;
      if (finalizedGenomeId) setValue("genome_id", finalizedGenomeId);
      setReferenceUploadProgress(null);
      setStatus({ type: "success", message: t("genome.indexedReady") });
      setIndexJobId(null);
    } else if (
      ["failed", "interrupted", "cancelled"].includes(indexJob?.status)
    ) {
      setReferenceUploadProgress(null);
      setStatus({
        type: "error",
        message: indexJob.error || t("genome.indexFailed"),
      });
      setIndexJobId(null);
    } else if (indexJob) {
      setReferenceUploadProgress((previous) =>
        previous
          ? {
              ...previous,
              percent: indexJob.progress?.percent ?? previous.percent,
              message: indexJob.progress?.message || previous.message,
            }
          : previous,
      );
    }
  }, [indexJob, t, setValue]);

  useEffect(() => {
    if (!specificityJobId || !specificityJob) return;
    const specificity = specificityJob.result || specificityJob.output;
    const engineResults = Array.isArray(specificity?.results)
      ? specificity.results
      : [];
    const bowtie =
      engineResults.find((item) => item.engine === "Bowtie 1") ||
      (specificity?.engine === "Bowtie 1" ? specificity : null);
    const blast =
      engineResults.find((item) => item.engine === "NCBI BLAST+") ||
      (specificity?.engine === "NCBI BLAST+" ? specificity : null);
    const specificityErrors = specificity?.errors || {};
    const specificityReportError = Object.values(specificityErrors)
      .filter(Boolean)
      .join("; ");
    if (specificity) {
      setResult((current) => {
        if (!current || current.specificity_job_id !== specificityJobId)
          return current;
        const candidatePairs = getSpecificityCandidates(current);
        const mergedPairs = Array.isArray(specificity.results)
          ? mergeCombinedSpecificityReports(candidatePairs, specificity)
          : mergeSpecificityReports(candidatePairs, specificity);
        const visiblePairs = limitRequestedPairs(mergedPairs, current);
        const specificityReportWarning =
          mergedPairs.reportWarning ||
          current.specificity_report_warning ||
          null;
        return {
          ...current,
          pairs: visiblePairs,
          screening_candidates: undefined,
          specificity,
          specificity_report_warning: specificityReportWarning,
          specificity_status: specificityJob.status,
          specificity_error:
            specificityJob.error ||
            specificityReportError ||
            current.specificity_error,
          specificity_engine: specificity.engine || current.specificity_engine,
          bowtie_status: bowtie
            ? specificityJob.status
            : specificityErrors.bowtie
              ? "failed"
              : current.bowtie_status,
          bowtie_scope: bowtie?.scope || current.bowtie_scope,
          bowtie_summary: bowtie?.summary || current.bowtie_summary,
          bowtie_error:
            specificityJob.error ||
            specificityErrors.bowtie ||
            current.bowtie_error,
          blast_status: blast
            ? specificityJob.status
            : specificityErrors.blast
              ? "failed"
              : current.blast_status,
          blast_scope:
            blast?.scope || (blast ? "whole_genome" : current.blast_scope),
          blast_summary: blast?.summary || current.blast_summary,
          blast_error:
            specificityJob.error ||
            specificityErrors.blast ||
            current.blast_error,
        };
      });
    }
    if (
      ["failed", "interrupted", "cancelled"].includes(specificityJob.status)
    ) {
      setStatus({
        type: "warning",
        message: specificityJob.error || t("design.specificityGenomeFailed"),
      });
      setSpecificityJobId(null);
    } else if (["completed", "succeeded"].includes(specificityJob.status)) {
      setSpecificityJobId(null);
    }
  }, [specificityJobId, specificityJob, t]);

  // Sync initialSequence from app shell
  useEffect(() => {
    if (initialSequence && initialSequence !== sequence) {
      // A template pushed in from the shell replaces the editor content. The
      // loaded-segment claim is not cleared explicitly: `loadedSegmentActive`
      // accepts it again only when the pushed bytes are byte-identical, which is
      // exactly the IndexedDB refresh path (V11-ND-1), and rejects it otherwise.
      setValue("sequence", initialSequence);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialSequence]);

  function updateSequence(value) {
    // A replaced template drops the genomic claim by content, not by an explicit
    // release: see `loadedSegmentActive` (coordinate claim invariant above).
    setValue("sequence", value);
    onSequenceChange?.(value);
  }

  async function extractCoordinateRegion() {
    if (!selectedGenomeId || !coordinateSeqid || !coordinateSelection) {
      setStatus({ type: "error", message: t("genome.coordinateMissing") });
      return;
    }
    try {
      const data = await coordinateMutation.mutateAsync({
        genomeId: selectedGenomeId,
        seqid: coordinateSeqid,
        position: coordinateSelection.position,
        upstream: coordinateSelection.upstream,
        downstream: coordinateSelection.downstream,
      });
      updateSequence(data.sequence);
      // Record what is now in the editor: the backend returns 0-based [start,
      // end) plus the 1-based extraction position, so the submitted claim can be
      // rebuilt without re-deriving it from the (edited) form fields.
      const extractedStart = Number(data.start);
      const extractedEnd = Number(data.end);
      const extractedLength = Number.isFinite(Number(data.length))
        ? Number(data.length)
        : extractedEnd - extractedStart;
      setLoadedSegment(
        Number.isFinite(extractedStart) && data.sequence
          ? {
              genomeId: selectedGenomeId,
              seqid: coordinateSeqid,
              start: extractedStart,
              end: Number.isFinite(extractedEnd)
                ? extractedEnd
                : extractedStart + extractedLength,
              length: extractedLength,
              position: Number.isFinite(Number(data.position))
                ? Number(data.position)
                : null,
              fingerprint: sequenceFingerprint(data.sequence),
            }
          : null,
      );
      if (coordinateSelection.customRange) {
        setValue("coordinate_interval_start", String(Number(data.start) + 1));
        setValue("coordinate_interval_end", String(Number(data.end)));
        if (coordinatePosition == null || coordinatePosition === "")
          setValue("coordinate_position", String(Number(data.position)));
      }
      setValue("included_regions", "0," + data.length);
      setValue("target_regions", data.target_start + ",1");
      setStatus({
        type: "success",
        message: t("genome.coordinateExtracted", {
          start: data.start + 1,
          end: data.end,
        }),
      });
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) });
    }
  }

  async function handleGenomeUpload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const validation = validateUploadFile(file, {
      extensions: REFERENCE_FASTA_EXTENSIONS,
      maxBytes: MAX_GENOME_UPLOAD_SIZE,
    });
    if (validation) {
      setStatus({
        type: "error",
        message:
          validation === "too_large"
            ? t("upload.fileTooLarge", {
                size: formatBytes(MAX_GENOME_UPLOAD_SIZE),
              })
            : validation === "empty"
              ? t("upload.fileEmpty")
              : t("upload.fileType", {
                  extensions: REFERENCE_FASTA_EXTENSIONS.join(", "),
                }),
      });
      event.target.value = "";
      return;
    }
    referenceUploadAbortRef.current?.abort();
    if (indexJobId) cancelJobMutation.mutate(indexJobId);
    setIndexJobId(null);
    const operationId = ++referenceUploadGenerationRef.current;
    const isCurrentOperation = () =>
      referenceUploadGenerationRef.current === operationId;
    const controller = new AbortController();
    referenceUploadAbortRef.current = controller;
    setReferenceUploadProgress({
      percent: 0,
      loaded: 0,
      total: file.size,
      fileName: file.name,
      phase: "uploading",
    });
    setStatus({
      type: "info",
      message: t("upload.readingFile", { name: file.name }),
    });
    try {
      const response = await uploadGenomeMutation.mutateAsync({
        file,
        signal: controller.signal,
        uploadProgress: (event) => {
          if (isCurrentOperation())
            setReferenceUploadProgress((previous) => ({
              ...previous,
              ...event,
              fileName: file.name,
              phase: "uploading",
            }));
        },
      });
      if (!isCurrentOperation()) return;
      setValue(
        "genome_id",
        response.genome_id || response.upload?.genome_id || "",
      );
      const jobId = response.index_job?.job_id;
      setReferenceUploadProgress(
        jobId
          ? {
              percent: 0,
              fileName: file.name,
              phase: "indexing",
              jobId,
              message: t("genome.indexingStarted"),
            }
          : null,
      );
      setIndexJobId(jobId);
      setStatus({ type: "info", message: t("genome.indexing") });
    } catch (err) {
      if (!isCurrentOperation()) return;
      if (err?.name === "AbortError")
        setStatus({ type: "info", message: t("upload.cancelled") });
      else setStatus({ type: "error", message: err.message || String(err) });
      setReferenceUploadProgress(null);
    } finally {
      if (referenceUploadAbortRef.current === controller)
        referenceUploadAbortRef.current = null;
      event.target.value = "";
    }
  }

  function cancelReferenceUpload() {
    referenceUploadGenerationRef.current += 1;
    referenceUploadAbortRef.current?.abort();
    referenceUploadAbortRef.current = null;
    if (indexJobId) cancelJobMutation.mutate(indexJobId);
    setIndexJobId(null);
    setReferenceUploadProgress(null);
    setStatus({ type: "info", message: t("upload.cancelled") });
  }

  async function attachReferenceFiles() {
    if (
      !selectedGenomeId ||
      (!annotationFile && !repeatAnnotationFile && !faiFile)
    )
      return;
    try {
      await supportingFilesMutation.mutateAsync({
        genomeId: selectedGenomeId,
        annotation: annotationFile,
        repeatAnnotation: repeatAnnotationFile,
        fai: faiFile,
      });
      setAnnotationFile(null);
      setRepeatAnnotationFile(null);
      setFaiFile(null);
      setStatus({
        type: "success",
        message: t("genome.supportingFilesAttached"),
      });
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) });
    }
  }

  function removeSelectedGenome() {
    if (selectedGenomeId) setConfirmDeleteOpen(true);
  }

  async function confirmRemoveGenome() {
    if (!selectedGenomeId) return;
    setConfirmDeleteOpen(false);
    try {
      await deleteGenomeMutation.mutateAsync(selectedGenomeId);
      setValue("genome_id", "");
      setValue("coordinate_seqid", "");
      updateSequence("");
      setStatus({ type: "success", message: t("genome.deleted") });
    } catch (err) {
      setStatus({ type: "error", message: err.message || String(err) });
    }
  }

  async function onSubmit(data) {
    if (designSubmissionInFlightRef.current) return;
    designSubmissionInFlightRef.current = true;
    try {
      const validation = validateSequenceText(data.sequence);
      if (!validation.ok) {
        const reason =
          validation.invalid.length > 0
            ? `${t("design.invalidSequence")}: ${validation.invalid.join(", ")}`
            : t("design.noSequence");
        setStatus({ type: "error", message: reason });
        return;
      }
      const cleaned = validation.sequence;
      setStatus(null);

      const sizeParts = parseRange(data.primer_size);
      const tmParts = parseRange(data.primer_tm);
      const gcParts = parseRange(data.primer_gc);
      const prodParts = parseRange(data.product_size);

      const regionInputs = {
        included: parseRegions(data.included_regions, cleaned.length),
        target: parseRegions(data.target_regions, cleaned.length),
        excluded: parseRegions(data.excluded_regions, cleaned.length),
      };
      if (
        Object.values(regionInputs).some(
          (input) => input.invalid || input.outOfBounds,
        )
      ) {
        const message = Object.values(regionInputs).some(
          (input) => input.invalid,
        )
          ? t("design.regionInputError")
          : t("design.regionOutOfBounds", { length: cleaned.length });
        setStatus({ type: "error", message });
        return;
      }
      const included = regionInputs.included.regions;
      const targets = regionInputs.target.regions;
      const excluded = regionInputs.excluded.regions;

      const { values: advancedGlobalArgs, errors: advancedErrors } =
        parseAdvancedGlobalArgs(data.global_args);
      if (advancedErrors.length > 0) {
        const visibleKeys = advancedErrors
          .slice(0, 5)
          .map(({ key }) => key)
          .join(", ");
        const remaining = advancedErrors.length - 5;
        const suffix = remaining > 0 ? " (+" + remaining + ")" : "";
        setAdvancedOpen(true);
        setStatus({
          type: "error",
          message:
            language === "zh"
              ? t("design.advancedParamsError", {
                  count: advancedErrors.length,
                }) +
                "：" +
                visibleKeys +
                suffix
              : t("design.advancedParamsError", {
                  count: advancedErrors.length,
                }) +
                ": " +
                visibleKeys +
                suffix,
        });
        return;
      }

      setResult(null);
      setDesignRunId(null);
      setSpecificityJobId(null);

      const payload = {
        sequence: cleaned,
        genome_id: data.genome_id || null,
        sequence_id: data.sequence_id || null,
        sequence_name: data.sequence_name || null,
        // All-or-nothing, loaded-segment driven (coordinate claim invariant above):
        // a chromosome claim is only sent when it really describes this template.
        ...coordinateClaim,
        context_window_start: contextData?.start ?? null,
        context_window_end: contextData?.end ?? null,
        task_mode: data.task_mode || "pick_pcr_primers",
        primer_type: data.primer_type || "pair",
        num_return: Number(data.num_return) || 3,
        primer_size_min: sizeParts[0] ?? 18,
        primer_size_opt: sizeParts[1] ?? 20,
        primer_size_max: sizeParts[2] ?? 27,
        primer_tm_min: tmParts[0] ?? 56,
        primer_tm_opt: tmParts[1] ?? 60,
        primer_tm_max: tmParts[2] ?? 64,
        primer_gc_min: gcParts[0] ?? 30,
        primer_gc_max: gcParts[1] ?? 70,
        product_size_ranges:
          prodParts.length >= 2
            ? [[prodParts[0] ?? 80, prodParts[1] ?? 400]]
            : [[80, 400]],
        included_regions: included,
        target_regions: targets,
        excluded_regions: excluded,
        auto_optimize: !!data.auto_optimize,
        global_args: {
          ...advancedGlobalArgs,
          PRIMER_EXPLAIN_FLAG: data.explain_results ? 1 : 0,
        },
        screen_specificity: !!data.screen_specificity,
        specificity_max_mismatches:
          Number(data.specificity_max_mismatches) || 0,
        specificity_prefilter_min_primer3_score: Number.isFinite(
          Number(data.specificity_prefilter_min_primer3_score),
        )
          ? Number(data.specificity_prefilter_min_primer3_score)
          : 60,
        specificity_prefilter_min_validation_score: Number.isFinite(
          Number(data.specificity_prefilter_min_validation_score),
        )
          ? Number(data.specificity_prefilter_min_validation_score)
          : 60,
        specificity_candidate_multiplier: Number.isFinite(
          Number(data.specificity_candidate_multiplier),
        )
          ? Number(data.specificity_candidate_multiplier)
          : 10,
        specificity_candidate_cap: Number.isFinite(
          Number(data.specificity_candidate_cap),
        )
          ? Number(data.specificity_candidate_cap)
          : 200,
        bowtie_enabled: false,
        bowtie_window_scoring: false,
        bowtie_max_mismatches: Number.isFinite(
          Number(data.specificity_max_mismatches),
        )
          ? Math.min(3, Math.max(0, Number(data.specificity_max_mismatches)))
          : 2,
        bowtie_window_size: 10000,
        boundary_protection: { enabled: Boolean(data.boundary_protection) },
        prefer_terminal_gc: Boolean(data.prefer_terminal_gc),
      };

      try {
        const res = await designMutation.mutateAsync(payload);
        let enriched = res;
        if (res.specificity_job_id) {
          setSpecificityJobId(res.specificity_job_id);
        } else if (
          data.screen_specificity &&
          !selectedGenomeId &&
          getSpecificityCandidates(res).length
        ) {
          try {
            const candidatePairs = getSpecificityCandidates(res);
            const localSpecificity = await specificityMutation.mutateAsync({
              sequence: cleaned,
              pairs: candidatePairs,
              maxMismatches: Number(data.specificity_max_mismatches) || 0,
            });
            const specificity = {
              ...localSpecificity,
              engine: "Local template",
              scope: "template",
            };
            const mergedPairs = mergeSpecificityReports(
              candidatePairs,
              specificity,
            );
            enriched = {
              ...res,
              pairs: limitRequestedPairs(mergedPairs, res),
              screening_candidates: undefined,
              specificity,
              specificity_report_warning: mergedPairs.reportWarning || null,
              specificity_status: "completed",
            };
          } catch (specificityError) {
            setStatus({
              type: "warning",
              message: specificityError.message || String(specificityError),
            });
          }
        } else if (["unavailable", "failed"].includes(res.specificity_status)) {
          setStatus({
            type: "warning",
            message:
              res.specificity_error || t("design.specificityBlastUnavailable"),
          });
        }
        const newRunId =
          "run-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
        enriched = { ...enriched, design_run_id: newRunId };
        persistDesignResult({
          result: enriched,
          specificityJobId: res.specificity_job_id || null,
        });
        setDesignRunId(newRunId);
        setResult(enriched);
        if (res.status === "no_primers") {
          setStatus({
            type: "warning",
            message: res.message || t("design.noPrimers"),
          });
        } else if (
          !res.specificity_job_id &&
          !["unavailable", "failed"].includes(res.specificity_status) &&
          !(data.screen_specificity && !selectedGenomeId)
        ) {
          setStatus({
            type: "success",
            message: t("design.pairsFound", { count: res.pair_count ?? 0 }),
          });
        }
      } catch (err) {
        setStatus({ type: "error", message: err.message || String(err) });
      }
    } finally {
      designSubmissionInFlightRef.current = false;
    }
  }

  async function handleFileUpload(e) {
    const file = e.target.files?.[0];
    if (fileRef.current) fileRef.current.value = "";
    if (!file) return;
    let text;
    try {
      // Compressed input is decompressed (BGZF block by block) instead of being
      // decoded as text; a raw byte read would silently produce mojibake.
      text = await readSequenceFileText(file);
    } catch (error) {
      setStatus({
        type: "error",
        message: t(error?.i18nKey || "header.sequenceFileReadFailed"),
      });
      return;
    }
    const records = parseFastaRecords(text);
    if (records.length > 0) {
      const record = records[0];
      updateSequence(record.sequence);
      setValue("sequence_id", record.id);
      setValue("sequence_name", record.name);
      if (records.length > 1)
        setStatus({
          type: "success",
          message: t("design.fastaFirstRecord", {
            count: records.length,
            name: record.name,
          }),
        });
    } else {
      updateSequence(text);
      setValue("sequence_id", "");
      setValue("sequence_name", "");
    }
  }

  function resetForm() {
    reset({ ...DESIGN_DRAFT_DEFAULTS, sequence: "" });
    setSpecificityJobId(null);
    setDesignRunId(null);
    clearStoredDraft();
    clearStoredDesignResult();
    setLoadedSegment(null);
    setResult(null);
    setStatus(null);
    updateSequence("");
  }

  // Client-side metrics for the preview. Keep these O(n) passes out of the
  // render path when unrelated form fields change.
  const { sequenceValidation, cleaned, clientMetrics } = useMemo(() => {
    const validation = validateSequenceText(sequence || "");
    const sequenceValue = validation.sequence;
    return {
      sequenceValidation: validation,
      cleaned: sequenceValue,
      clientMetrics: sequenceValue
        ? {
            length: sequenceValue.length,
            gc_content:
              (sequenceValue.match(/[GC]/gi) || []).length /
              sequenceValue.length,
            n_count: (sequenceValue.match(/N/gi) || []).length,
            invalid_count: validation.invalid.length,
          }
        : null,
    };
  }, [sequence]);
  const annotationFeatures = useMemo(() => {
    // The annotation tracks are drawn in template coordinates by subtracting the
    // genomic offset. Without a verified loaded segment that subtraction would
    // fabricate positions, so nothing is drawn (coordinate claim invariant).
    if (!featureRegion || featureDataLoading || !loadedSegmentActive) return [];
    return (featureData?.items || [])
      .filter((feature) => {
        const source = String(feature.source || "").toLowerCase();
        const type = String(feature.type || "").toLowerCase();
        return (
          source === "orf" ||
          feature.annotation_format === "gff" ||
          type === "cds" ||
          type === "gene" ||
          type === "exon" ||
          ["gff", "gff3", "gtf"].includes(source)
        );
      })
      .filter(
        (feature) => !coordinateSeqid || feature.seqid === coordinateSeqid,
      )
      .map((feature, index) => {
        // Public genome feature coordinates are normalized to 1-based
        // inclusive values by the parser; convert once for this viewport.
        const rawStart = Number(feature.start) || 0;
        const rawEnd = Number(feature.end) || rawStart + 1;
        return {
          ...feature,
          start: rawStart - 1 - coordinateOffset,
          end: rawEnd - coordinateOffset,
          label:
            feature.feature_id ||
            feature.attributes?.Name ||
            feature.attributes?.gene ||
            feature.type ||
            "CDS",
          feature_id: feature.feature_id || "feature-" + index,
        };
      })
      .filter(
        (feature) =>
          feature.end > 0 &&
          feature.start < (cleaned?.length || Number.MAX_SAFE_INTEGER),
      )
      .map((feature) => ({
        ...feature,
        start: Math.max(0, feature.start),
        end: Math.min(cleaned?.length || feature.end, feature.end),
      }));
  }, [
    featureData?.items,
    featureDataLoading,
    featureRegion,
    coordinateSeqid,
    coordinateOffset,
    loadedSegmentActive,
    cleaned?.length,
  ]);

  function loadExampleSequence() {
    // The example is not the extracted segment, so `loadedSegmentActive` rejects
    // the claim once these bytes land in the editor.
    setValue("sequence", EXAMPLE_SEQUENCE, { shouldValidate: true });
    onSequenceChange?.(EXAMPLE_SEQUENCE);
  }

  function openSaveTemplate() {
    if (!cleaned) {
      setStatus({ type: "error", message: t("design.noSequence") });
      return;
    }
    setStatus(null);
    setSaveTemplateOpen(true);
  }

  async function saveTemplate(name) {
    if (!cleaned) {
      setStatus({ type: "error", message: t("design.noSequence") });
      return false;
    }
    try {
      await saveTemplateMutation.mutateAsync({ name, sequence: cleaned });
      setSaveTemplateOpen(false);
      setStatus({ type: "success", message: t("template.saved") });
      return true;
    } catch (err) {
      setStatus({
        type: "error",
        message: err?.message || t("template.saveFailed"),
      });
      return false;
    }
  }

  return (
    <div className="page-shell grid min-w-0 gap-4 xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)] xl:gap-5">
      {/* Left: form. Keep a full-width form on tablet to avoid a cramped result panel. */}
      <div className="min-w-0 space-y-4">
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2 pb-3">
            <CardTitle className="text-lg">{t("design.title")}</CardTitle>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => fileRef.current?.click()}
              >
                <Upload className="h-4 w-4" /> {t("upload")}
              </Button>
              <input
                ref={fileRef}
                type="file"
                accept={SEQUENCE_TEXT_ACCEPT}
                className="hidden"
                aria-label={t("upload")}
                onChange={handleFileUpload}
              />
              <Button variant="ghost" size="sm" onClick={resetForm}>
                <RotateCcw className="h-4 w-4" /> {t("reset")}
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
              <div className="rounded-lg border border-primary/20 bg-primary/5 p-3">
                <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
                  <Database className="h-4 w-4" />
                  {t("genome.referenceFiles")}
                </div>
                <p className="mb-3 text-xs leading-relaxed text-muted-foreground">
                  {t("genome.referenceFilesHint")}
                </p>
                <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
                  <Controller
                    control={control}
                    name="genome_id"
                    render={({ field }) => (
                      <SearchableSelect
                        ref={field.ref}
                        id="reference-genome"
                        value={field.value || ""}
                        onValueChange={field.onChange}
                        onBlur={field.onBlur}
                        options={referenceGenomeOptions}
                        placeholder={t("genome.selectReference")}
                        searchable={referenceGenomeOptions.length > 5}
                        searchPlaceholder={t("genome.searchReference")}
                        emptyText={t("genome.noReferenceMatch")}
                        clearLabel={t("genome.clearReferenceSearch")}
                        aria-label={t("genome.referenceGenome")}
                      />
                    )}
                  />
                  <label
                    className={
                      "inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-md border bg-background px-3 py-2 text-xs hover:bg-muted " +
                      (uploadGenomeMutation.isPending || indexJobId
                        ? "pointer-events-none opacity-60"
                        : "")
                    }
                  >
                    <FilePlus2 className="h-3.5 w-3.5" />{" "}
                    {t("genome.uploadReference")}
                    <input
                      type="file"
                      accept={REFERENCE_FASTA_ACCEPT}
                      className="hidden"
                      onChange={handleGenomeUpload}
                      disabled={
                        uploadGenomeMutation.isPending || Boolean(indexJobId)
                      }
                    />
                  </label>
                </div>
                {selectedGenomeId && (
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span>
                      {selectedGenome?.indexed
                        ? t("genome.indexed")
                        : t("genome.indexing")}
                    </span>
                    {selectedGenome?.annotation_filename && (
                      <span className="rounded bg-background px-1.5 py-0.5">
                        GFF/CDS: {selectedGenome.annotation_filename}
                      </span>
                    )}
                    {hasRepeatAnnotation && (
                      <span className="rounded bg-background px-1.5 py-0.5">
                        {t("genome.repeatAnnotationShort")}:{" "}
                        {selectedGenome.annotation_filenames?.repeat ||
                          t("genome.attached")}
                      </span>
                    )}
                    {selectedGenome?.has_fai && (
                      <span className="rounded bg-background px-1.5 py-0.5">
                        FAI:{" "}
                        {selectedGenome.fai_filename || t("genome.attached")}
                      </span>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="ml-auto h-7 gap-1 px-2 text-xs text-destructive"
                      onClick={removeSelectedGenome}
                      disabled={deleteGenomeMutation.isPending}
                    >
                      <Trash2 className="h-3 w-3" />
                      {t("genome.deleteReference")}
                    </Button>
                  </div>
                )}
                {selectedGenomeId && (
                  <div className="mt-3 grid gap-2 sm:grid-cols-2">
                    <label className="flex cursor-pointer items-center gap-2 rounded border bg-background px-2 py-1.5 text-xs">
                      <span className="flex-1">
                        {annotationFile?.name || t("genome.chooseAnnotation")}
                      </span>
                      <input
                        type="file"
                        accept={REFERENCE_ANNOTATION_ACCEPT}
                        className="hidden"
                        onChange={(event) =>
                          setAnnotationFile(event.target.files?.[0] || null)
                        }
                      />
                    </label>
                    <label className="flex cursor-pointer items-center gap-2 rounded border bg-background px-2 py-1.5 text-xs">
                      <span className="flex-1">
                        {repeatAnnotationFile?.name ||
                          t("genome.chooseRepeatAnnotation")}
                      </span>
                      <input
                        type="file"
                        accept={REFERENCE_ANNOTATION_ACCEPT}
                        className="hidden"
                        onChange={(event) =>
                          setRepeatAnnotationFile(
                            event.target.files?.[0] || null,
                          )
                        }
                      />
                    </label>
                    <label className="flex cursor-pointer items-center gap-2 rounded border bg-background px-2 py-1.5 text-xs">
                      <span className="flex-1">
                        {faiFile?.name || t("genome.chooseFai")}
                      </span>
                      <input
                        type="file"
                        accept=".fai"
                        className="hidden"
                        onChange={(event) =>
                          setFaiFile(event.target.files?.[0] || null)
                        }
                      />
                    </label>
                  </div>
                )}
                {selectedGenomeId &&
                  (annotationFile || repeatAnnotationFile || faiFile) && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="mt-2 h-7 w-full gap-1 text-xs"
                      onClick={attachReferenceFiles}
                      disabled={
                        supportingFilesMutation.isPending ||
                        !selectedGenome?.indexed
                      }
                    >
                      <Upload className="h-3 w-3" />
                      {supportingFilesMutation.isPending
                        ? t("genome.attaching")
                        : t("genome.attachSupporting")}
                    </Button>
                  )}
                {referenceUploadProgress && (
                  <div
                    className="mt-2 space-y-2 rounded-md border border-primary/20 bg-primary/5 p-3"
                    role="status"
                    aria-live="polite"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="flex min-w-0 items-center gap-1.5 text-muted-foreground">
                        <Loader2
                          className="h-3 w-3 shrink-0 animate-spin"
                          aria-hidden="true"
                        />
                        <span className="truncate">
                          {referenceUploadProgress.message ||
                            (referenceUploadProgress.phase === "indexing"
                              ? t("genome.indexing")
                              : t("genome.uploading"))}
                        </span>
                      </span>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="-mr-2 h-8 shrink-0 gap-1 px-2 text-xs text-destructive"
                        onClick={cancelReferenceUpload}
                        disabled={cancelJobMutation.isPending}
                      >
                        <X className="h-3 w-3" />
                        {t("upload.cancel")}
                      </Button>
                    </div>
                    {referenceUploadProgress.fileName && (
                      <div
                        className="truncate font-mono text-xs text-muted-foreground"
                        title={referenceUploadProgress.fileName}
                      >
                        {referenceUploadProgress.fileName}
                      </div>
                    )}
                    <div className="flex items-center gap-2">
                      <ProgressBar
                        value={referenceUploadProgress.percent ?? null}
                        label={t("upload.progress")}
                        className="flex-1"
                      />
                      {referenceUploadProgress.percent != null && (
                        <span className="w-10 text-right text-xs font-medium text-muted-foreground">
                          {Math.round(referenceUploadProgress.percent)}%
                        </span>
                      )}
                    </div>
                    {referenceUploadProgress.loaded != null &&
                      referenceUploadProgress.total > 0 &&
                      referenceUploadProgress.phase !== "indexing" && (
                        <div className="text-xs text-muted-foreground">
                          {formatBytes(referenceUploadProgress.loaded)} /{" "}
                          {formatBytes(referenceUploadProgress.total)}
                        </div>
                      )}
                  </div>
                )}
              </div>
              <div className="rounded-lg border p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <MapPin className="h-4 w-4" />
                    {t("genome.coordinateDesign")}
                  </div>
                  <Controller
                    control={control}
                    name="coordinate_mode"
                    render={({ field }) => (
                      <Switch
                        aria-label={t("genome.coordinateDesign")}
                        checked={Boolean(field.value)}
                        onCheckedChange={field.onChange}
                      />
                    )}
                  />
                </div>
                <ContextHelp
                  helpId="genome-coordinates"
                  title={t("help.coordinates")}
                  firstVisit={false}
                >
                  {t("genome.coordinateHint")}
                </ContextHelp>
                {coordinateMode && (
                  <div className="grid gap-2 sm:grid-cols-2">
                    <FormField
                      label={t("genome.chromosome")}
                      htmlFor="coordinate-seqid"
                    >
                      <Controller
                        control={control}
                        name="coordinate_seqid"
                        render={({ field }) => (
                          <SearchableSelect
                            ref={field.ref}
                            id="coordinate-seqid"
                            value={field.value || ""}
                            onValueChange={field.onChange}
                            onBlur={field.onBlur}
                            options={chromosomeOptions}
                            placeholder={t("genome.selectChromosome")}
                            searchPlaceholder={t("genome.searchChromosome")}
                            emptyText={t("genome.noChromosomeMatch")}
                            clearLabel={t("genome.clearChromosomeSearch")}
                            disabled={!selectedGenomeId}
                          />
                        )}
                      />
                    </FormField>
                    <FormField
                      label={t("genome.coordinatePosition")}
                      htmlFor="coordinate-position"
                      hint={
                        coordinateCustomRange
                          ? t("genome.coordinateRangePositionHint")
                          : t("genome.coordinatePositionHint")
                      }
                    >
                      <Input
                        id="coordinate-position"
                        type="number"
                        min="1"
                        aria-invalid={coordinateRangeInvalid || undefined}
                        {...register("coordinate_position")}
                      />
                    </FormField>
                    <div className="flex items-center justify-between gap-3 rounded-md border bg-muted/20 px-3 py-2 sm:col-span-2">
                      <div className="min-w-0">
                        <div className="text-xs font-medium">
                          {t("genome.customInterval")}
                        </div>
                        <div
                          id="coordinate-custom-interval-hint"
                          className="text-xs leading-relaxed text-muted-foreground"
                        >
                          {t("genome.customIntervalHint")}
                        </div>
                      </div>
                      <Controller
                        control={control}
                        name="coordinate_custom_range"
                        render={({ field }) => (
                          <Switch
                            checked={Boolean(field.value)}
                            onCheckedChange={field.onChange}
                            aria-label={t("genome.customInterval")}
                          />
                        )}
                      />
                    </div>
                    {coordinateCustomRange ? (
                      <>
                        <FormField
                          label={t("genome.coordinateRangeStart")}
                          htmlFor="coordinate-interval-start"
                        >
                          <Input
                            id="coordinate-interval-start"
                            type="number"
                            min="1"
                            aria-describedby={
                              coordinateRangeInvalid
                                ? "coordinate-custom-interval-hint coordinate-interval-error"
                                : "coordinate-custom-interval-hint"
                            }
                            aria-invalid={coordinateRangeInvalid || undefined}
                            {...register("coordinate_interval_start")}
                          />
                        </FormField>
                        <FormField
                          label={t("genome.coordinateRangeEnd")}
                          htmlFor="coordinate-interval-end"
                        >
                          <Input
                            id="coordinate-interval-end"
                            type="number"
                            min="1"
                            aria-describedby={
                              coordinateRangeInvalid
                                ? "coordinate-custom-interval-hint coordinate-interval-error"
                                : "coordinate-custom-interval-hint"
                            }
                            aria-invalid={coordinateRangeInvalid || undefined}
                            {...register("coordinate_interval_end")}
                          />
                        </FormField>
                      </>
                    ) : (
                      <>
                        <FormField
                          label={t("genome.upstream")}
                          htmlFor="design-coordinate-upstream"
                        >
                          <Input
                            id="design-coordinate-upstream"
                            type="number"
                            min="0"
                            {...register("coordinate_upstream")}
                          />
                        </FormField>
                        <FormField
                          label={t("genome.downstream")}
                          htmlFor="design-coordinate-downstream"
                        >
                          <Input
                            id="design-coordinate-downstream"
                            type="number"
                            min="0"
                            {...register("coordinate_downstream")}
                          />
                        </FormField>
                      </>
                    )}
                    {coordinateSelection && (
                      <div className="rounded-md border border-primary/15 bg-primary/5 px-3 py-2 text-xs text-muted-foreground sm:col-span-2">
                        {t(
                          "genome.coordinateResolvedRange",
                          coordinateSelection,
                        )}
                      </div>
                    )}
                    {coordinateRangeInvalid && (
                      <div
                        id="coordinate-interval-error"
                        className="rounded-md border border-destructive/20 bg-destructive/5 px-3 py-2 text-xs text-destructive sm:col-span-2"
                        role="alert"
                      >
                        {t("genome.coordinateInvalidRange")}
                      </div>
                    )}
                    <Button
                      type="button"
                      variant="secondary"
                      className="gap-1 sm:col-span-2"
                      onClick={extractCoordinateRegion}
                      disabled={
                        coordinateMutation.isPending ||
                        !selectedGenomeId ||
                        !coordinateSelection
                      }
                    >
                      <MapPin className="h-3.5 w-3.5" />
                      {coordinateMutation.isPending
                        ? t("genome.extracting")
                        : t("genome.extractRegion")}
                    </Button>
                  </div>
                )}
              </div>
              <FormField
                label={t("design.sequenceLabel")}
                htmlFor="design-sequence"
              >
                <div className="flex justify-end gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={openSaveTemplate}
                  >
                    <Save className="h-3.5 w-3.5" />
                    {t("design.saveAsTemplate")}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={loadExampleSequence}
                  >
                    {t("design.loadExampleSequence")}
                  </Button>
                </div>
                <Textarea
                  id="design-sequence"
                  className="mono min-h-[140px] resize-y text-sm"
                  placeholder={t("sequence.placeholder")}
                  spellCheck={false}
                  {...register("sequence", {
                    // Typing replaces the loaded template, so the persisted
                    // coordinate claim stops matching its fingerprint and is
                    // rejected by `loadedSegmentActive` (invariant above).
                    onChange: (e) => {
                      onSequenceChange?.(e.target.value);
                    },
                  })}
                />
                <div className="mt-2 flex justify-end">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setShowSequencePreview((v) => !v)}
                    disabled={!sequence}
                  >
                    <Eye className="h-4 w-4" />
                    {showSequencePreview
                      ? (language === "zh" ? "收起预览" : "Hide preview")
                      : (language === "zh" ? "预览序列" : "Preview sequence")}
                  </Button>
                </div>
                {showSequencePreview ? (
                  <SequencePreview text={sequence} language="FASTA" />
                ) : null}
              </FormField>

              {sequence && (
                <div
                  className={`rounded-md border px-2.5 py-2 text-xs ${sequenceValidation.ok ? "border-[color-mix(in_srgb,var(--success)_35%,var(--border))] bg-[var(--success-soft)] text-[var(--success)]" : "border-[color-mix(in_srgb,var(--danger)_35%,var(--border))] bg-[var(--danger-soft)] text-[var(--danger)]"}`}
                >
                  {sequenceValidation.ok
                    ? `${t("design.sequenceValid")} · ${sequenceValidation.length} bp`
                    : `${t("design.sequenceInvalid")}${sequenceValidation.invalid.length ? `: ${sequenceValidation.invalid.join(", ")}` : ""}`}
                </div>
              )}

              {cleaned && (
                <SequenceMetrics metrics={clientMetrics} sequence={cleaned} />
              )}

              {sequenceName && (
                <div className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/20 px-2.5 py-2 text-xs">
                  <span className="font-semibold text-foreground">FASTA</span>
                  <span className="font-mono text-primary">
                    {sequenceId || "—"}
                  </span>
                  <span className="text-muted-foreground">{sequenceName}</span>
                </div>
              )}
              <input type="hidden" {...register("sequence_id")} />
              <input type="hidden" {...register("sequence_name")} />

              <FormField
                label={t("design.numReturn")}
                htmlFor="design-num-return"
              >
                <Input
                  id="design-num-return"
                  type="number"
                  min={1}
                  max={100}
                  {...register("num_return")}
                />
                <p className="mt-1 text-xs text-muted-foreground">
                  {t("design.numReturnHint")}
                </p>
              </FormField>

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField
                  label={t("design.taskMode")}
                  htmlFor="design-task-mode"
                >
                  <Controller
                    control={control}
                    name="task_mode"
                    render={({ field }) => (
                      <Select
                        id="design-task-mode"
                        value={field.value ?? ""}
                        onChange={field.onChange}
                        onBlur={field.onBlur}
                      >
                        <option value="pick_pcr_primers">
                          {t("design.task.pickPcr")}
                        </option>
                        <option value="generic">
                          {t("design.task.generic")}
                        </option>
                        <option value="pick_pcr_primers_and_hybridization_probe">
                          {t("design.task.pickProbe")}
                        </option>
                        <option value="pick_left_only">
                          {t("design.task.leftOnly")}
                        </option>
                        <option value="pick_right_only">
                          {t("design.task.rightOnly")}
                        </option>
                        <option value="pick_hyb_probe_only">
                          {t("design.task.probeOnly")}
                        </option>
                        <option value="check_primers">
                          {t("design.task.check")}
                        </option>
                      </Select>
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.primerType")}
                  htmlFor="design-primer-type"
                >
                  <Controller
                    control={control}
                    name="primer_type"
                    render={({ field }) => (
                      <Select
                        id="design-primer-type"
                        value={field.value ?? ""}
                        onChange={field.onChange}
                        onBlur={field.onBlur}
                      >
                        <option value="pair">
                          {t("design.primerType.pair")}
                        </option>
                        <option value="left">
                          {t("design.primerType.left")}
                        </option>
                        <option value="right">
                          {t("design.primerType.right")}
                        </option>
                        <option value="probe">
                          {t("design.primerType.probe")}
                        </option>
                      </Select>
                    )}
                  />
                </FormField>
              </div>

              <div className="rounded-md border bg-muted/30 p-3 space-y-3">
                <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {t("design.basicParams")}
                </div>
                <FormField
                  label={t("design.productSize")}
                  hint={t("design.productSizeHint")}
                  labelId="design-product-size-label"
                >
                  <Controller
                    control={control}
                    name="product_size"
                    render={({ field }) => (
                      <NumberRangeInput
                        pair
                        labelId="design-product-size-label"
                        value={field.value}
                        onChange={field.onChange}
                        min={40}
                        max={1000000}
                      />
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.primerSize")}
                  labelId="design-primer-size-label"
                >
                  <Controller
                    control={control}
                    name="primer_size"
                    render={({ field }) => (
                      <NumberRangeInput
                        labelId="design-primer-size-label"
                        value={field.value}
                        onChange={field.onChange}
                        min={10}
                        max={50}
                      />
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.primerTm")}
                  labelId="design-primer-tm-label"
                >
                  <Controller
                    control={control}
                    name="primer_tm"
                    render={({ field }) => (
                      <NumberRangeInput
                        labelId="design-primer-tm-label"
                        value={field.value}
                        onChange={field.onChange}
                        min={30}
                        max={80}
                        step={0.5}
                      />
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.primerGc")}
                  labelId="design-primer-gc-label"
                >
                  <Controller
                    control={control}
                    name="primer_gc"
                    render={({ field }) => (
                      <NumberRangeInput
                        pair
                        labelId="design-primer-gc-label"
                        value={field.value}
                        onChange={field.onChange}
                        min={0}
                        max={100}
                        step={1}
                      />
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.terminalGc")}
                  hint={t("design.terminalGcHint")}
                  htmlFor="design-terminal-gc"
                >
                  <Controller
                    control={control}
                    name="prefer_terminal_gc"
                    render={({ field }) => (
                      <Switch
                        id="design-terminal-gc"
                        checked={!!field.value}
                        onCheckedChange={field.onChange}
                      />
                    )}
                  />
                </FormField>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField
                  label={t("design.autoOptimize")}
                  hint={t("design.autoOptimizeHint")}
                  htmlFor="design-auto-optimize"
                >
                  <div className="flex items-center gap-2">
                    <Controller
                      control={control}
                      name="auto_optimize"
                      render={({ field }) => (
                        <Switch
                          id="design-auto-optimize"
                          checked={!!field.value}
                          onCheckedChange={field.onChange}
                        />
                      )}
                    />
                    <span className="text-sm text-muted-foreground">
                      {watch("auto_optimize")
                        ? language === "zh"
                          ? "已启用"
                          : "Enabled"
                        : language === "zh"
                          ? "关闭"
                          : "Off"}
                    </span>
                  </div>
                </FormField>
                <FormField
                  label={t("design.boundaryProtection")}
                  hint={t("design.boundaryProtectionHint")}
                  htmlFor="design-boundary-protection"
                >
                  <div className="flex items-center gap-2">
                    <Controller
                      control={control}
                      name="boundary_protection"
                      render={({ field }) => (
                        <Switch
                          id="design-boundary-protection"
                          checked={!!field.value}
                          onCheckedChange={field.onChange}
                        />
                      )}
                    />
                    <span className="text-sm text-muted-foreground">
                      {watch("boundary_protection")
                        ? language === "zh"
                          ? "已启用"
                          : "Enabled"
                        : language === "zh"
                          ? "关闭"
                          : "Off"}
                    </span>
                  </div>
                </FormField>
              </div>

              <div className="space-y-3">
                <div className="flex items-center gap-1 text-xs text-muted-foreground">
                  <span>0-based · [start, end)</span>
                  <ContextHelp
                    helpId="design-coordinates"
                    title={t("help.coordinates")}
                  >
                    <p>{t("help.coordinateShort")}</p>
                    <details>
                      <summary className="cursor-pointer">
                        {t("help.legacy")}
                      </summary>
                      <p>{t("design.coordinateHint")}</p>
                    </details>
                  </ContextHelp>
                </div>
                <FormField
                  label={t("design.includedRegions")}
                  htmlFor="design-included-regions"
                >
                  <Input
                    id="design-included-regions"
                    placeholder={t("design.includedRegionsExample")}
                    {...register("included_regions")}
                  />
                  <RegionInputFeedback state={regionInputs.included} t={t} />
                </FormField>
                <FormField
                  label={t("design.targetRegions")}
                  htmlFor="design-target-regions"
                >
                  <Input
                    id="design-target-regions"
                    placeholder={t("design.targetRegionsExample")}
                    {...register("target_regions")}
                  />
                  <RegionInputFeedback state={regionInputs.target} t={t} />
                </FormField>
                <FormField
                  label={t("design.excludedRegions")}
                  htmlFor="design-excluded-regions"
                >
                  <Input
                    id="design-excluded-regions"
                    placeholder={t("design.excludedRegionsExample")}
                    {...register("excluded_regions")}
                  />
                  <RegionInputFeedback state={regionInputs.excluded} t={t} />
                </FormField>
                <details className="group rounded-md border border-primary/15 bg-primary/5 text-xs leading-relaxed">
                  <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 marker:hidden [&::-webkit-details-marker]:hidden">
                    <span className="font-semibold text-foreground">
                      {t("design.regionGuideTitle")}
                    </span>
                    <span className="min-w-0 text-xs font-normal text-muted-foreground">
                      {t("design.regionGuideSummary")}
                    </span>
                    <ChevronDown
                      className="ml-auto h-4 w-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
                      aria-hidden="true"
                    />
                  </summary>
                  <div className="grid gap-2 border-t border-primary/10 px-3 pb-3 pt-2.5 text-muted-foreground">
                    <div>
                      <span className="font-medium text-primary">
                        {t("design.includedRegions")}
                      </span>{" "}
                      · {t("design.includedRegionMeaning")}
                    </div>
                    <div>
                      <span className="font-medium text-warning">
                        {t("design.targetRegions")}
                      </span>{" "}
                      · {t("design.targetRegionMeaning")}
                    </div>
                    <div>
                      <span className="font-medium text-destructive">
                        {t("design.excludedRegions")}
                      </span>{" "}
                      · {t("design.excludedRegionMeaning")}
                    </div>
                  </div>
                </details>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField
                  label={t("design.explainResults")}
                  htmlFor="design-explain-results"
                >
                  <Controller
                    control={control}
                    name="explain_results"
                    render={({ field }) => (
                      <Switch
                        id="design-explain-results"
                        checked={!!field.value}
                        onCheckedChange={field.onChange}
                      />
                    )}
                  />
                </FormField>
                <FormField
                  label={t("design.screenSpecificity")}
                  hint={t("design.screenSpecificityHint")}
                  htmlFor="design-screen-specificity"
                >
                  <div className="space-y-2">
                    <Controller
                      control={control}
                      name="screen_specificity"
                      render={({ field }) => (
                        <Switch
                          id="design-screen-specificity"
                          checked={!!field.value}
                          onCheckedChange={field.onChange}
                        />
                      )}
                    />
                    {watch("screen_specificity") && (
                      <>
                        <Input
                          type="number"
                          min={0}
                          max={5}
                          {...register("specificity_max_mismatches")}
                          aria-label={t("design.maxMismatches")}
                        />
                        <details className="group rounded-md border border-primary/15 bg-primary/5 text-xs leading-relaxed">
                          <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-2 marker:hidden [&::-webkit-details-marker]:hidden">
                            <span className="font-semibold text-foreground">
                              {t("design.screeningPolicy")}
                            </span>
                            <ChevronDown
                              className="ml-auto h-3.5 w-3.5 text-muted-foreground transition-transform group-open:rotate-180"
                              aria-hidden="true"
                            />
                          </summary>
                          <div className="space-y-2 border-t border-primary/10 px-2.5 pb-2.5 pt-2">
                            <p className="text-xs text-muted-foreground">
                              {t("design.screeningPolicyHint")}
                            </p>
                            <div className="grid gap-2 sm:grid-cols-2">
                              <FormField
                                label={t("design.minPrimer3ScreenScore")}
                                htmlFor="design-min-primer3-score"
                              >
                                <Input
                                  id="design-min-primer3-score"
                                  type="number"
                                  min={0}
                                  max={100}
                                  step={1}
                                  {...register(
                                    "specificity_prefilter_min_primer3_score",
                                  )}
                                />
                              </FormField>
                              <FormField
                                label={t("design.minValidationScreenScore")}
                                htmlFor="design-min-validation-score"
                              >
                                <Input
                                  id="design-min-validation-score"
                                  type="number"
                                  min={0}
                                  max={100}
                                  step={1}
                                  {...register(
                                    "specificity_prefilter_min_validation_score",
                                  )}
                                />
                              </FormField>
                              <FormField
                                label={t(
                                  "design.specificityCandidateMultiplier",
                                )}
                                htmlFor="design-candidate-multiplier"
                              >
                                <Input
                                  id="design-candidate-multiplier"
                                  type="number"
                                  min={1}
                                  max={20}
                                  step={1}
                                  {...register(
                                    "specificity_candidate_multiplier",
                                  )}
                                />
                              </FormField>
                              <FormField
                                label={t("design.specificityCandidateCap")}
                                htmlFor="design-candidate-cap"
                              >
                                <Input
                                  id="design-candidate-cap"
                                  type="number"
                                  min={Math.max(
                                    1,
                                    Number(watch("num_return")) || 1,
                                  )}
                                  max={200}
                                  step={1}
                                  {...register("specificity_candidate_cap")}
                                />
                              </FormField>
                            </div>
                          </div>
                        </details>
                      </>
                    )}
                    {selectedGenome?.indexed && (
                      <div className="text-xs text-muted-foreground">
                        {t("design.autoBlastHint")}
                      </div>
                    )}
                  </div>
                </FormField>
              </div>

              <Button
                type="submit"
                className="w-full"
                disabled={designMutation.isPending || !cleaned}
              >
                <Play className="h-4 w-4" />
                {designMutation.isPending
                  ? t("design.designing")
                  : t("design.runDesign")}
              </Button>
              {/* 按钮被禁用时说明原因：静默禁用会让人反复点、以为什么坏了。 */}
              {!cleaned && !designMutation.isPending ? (
                <p className="mt-2 text-xs text-muted-foreground">
                  {t("design.runDisabledHint")}
                </p>
              ) : null}
            </form>
          </CardContent>
        </Card>

        {/* Advanced parameters */}
        <Card>
          <button
            type="button"
            className="flex w-full items-center justify-between p-4 text-left hover:bg-muted/30"
            onClick={() => setAdvancedOpen((v) => !v)}
            aria-expanded={advancedOpen}
            aria-controls="primer3-advanced-global-args"
          >
            <span className="flex items-center gap-2 text-sm font-semibold">
              <Settings2 className="h-4 w-4" />
              {t("design.advancedParams")}
              <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-normal text-muted-foreground">
                {activeGlobalArgCount > 0
                  ? activeGlobalArgNames.length > 0
                    ? t("design.advancedParamsActiveNames", {
                        count: activeGlobalArgCount,
                        names: activeGlobalArgNames.join(", "),
                      })
                    : t("design.advancedParamsActive", {
                        count: activeGlobalArgCount,
                      })
                  : SUPPORTED_GLOBAL_PARAM_COUNT}
              </span>
            </span>
            {advancedOpen ? (
              <ChevronDown className="h-4 w-4" />
            ) : (
              <ChevronRight className="h-4 w-4" />
            )}
          </button>
          {advancedOpen && (
            <CardContent
              id="primer3-advanced-global-args"
              className="space-y-4 pt-0"
            >
              <p className="text-xs leading-relaxed text-muted-foreground">
                {language === "zh"
                  ? "按类别展开可通过设计 API 提交的 global_args。填写值会覆盖基础表单；出于安全限制，文件路径和外部库参数不在浏览器中开放。"
                  : "Expand each category to access every global_args value accepted by the design API. Filled values override the basic form; file-path and external-library arguments stay backend-only for safety."}
              </p>
              {SUPPORTED_GLOBAL_PARAM_SECTIONS.map((section) => (
                <AdvancedSection
                  key={section.id}
                  section={section}
                  control={control}
                  register={register}
                  language={language}
                />
              ))}
            </CardContent>
          )}
        </Card>

        {status && status.type !== "error" && (
          <StatusMessage type={status.type} onDismiss={() => setStatus(null)}>
            {status.message}
          </StatusMessage>
        )}
      </div>

      {/* Right: results */}
      <div
        ref={resultsRef}
        id="primer-design-results"
        className="min-w-0 space-y-4"
      >
        {selectionUnavailable && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs text-warning"
          >
            <span>{t("design.selectionUnavailable")}</span>
            <button
              type="button"
              className="rounded px-2 py-1 hover:bg-warning/20"
              onClick={() => setSelectionUnavailable(false)}
            >
              {t("common.dismiss")}
            </button>
          </div>
        )}
        <GenomeContextPanel
          context={contextData}
          scopeKey={genomeContextScopeKey}
          features={contextFeatures}
          repeatFeatures={repeatFeatures}
          featuresTruncated={contextFeatureSummary.partial}
          featuresPage={contextFeatureSummary.page}
          featuresRequestedPage={contextFeaturePage}
          featuresPageSize={contextFeaturePageSize}
          onFeaturesPageSizeChange={changeContextFeaturePageSize}
          featureTypes={contextFeatureTypes}
          featureTypesLoading={contextFeatureTypesLoading}
          selectedFeatureType={contextFeatureType}
          onSelectFeatureType={changeContextFeatureType}
          featuresTotalPages={contextFeatureSummary.totalPages}
          featuresTotal={contextFeatureSummary.total}
          featuresLoadedCount={contextFeatureSummary.loadedPrimary}
          featuresAncestorCount={contextFeatureSummary.ancestorsIncluded}
          featuresUnresolvedParentIds={
            contextFeatureSummary.unresolvedParentIds
          }
          onFeaturesPageChange={(nextPage) =>
            setContextFeaturePage(Math.max(1, Number(nextPage) || 1))
          }
          selectedAnnotationId={selectedContextAnnotationId}
          onSelectAnnotationId={setSelectedContextAnnotationId}
          repeatFeaturesTruncated={Boolean(
            hasRepeatAnnotation && repeatFeatureSummary.partial,
          )}
          repeatFeaturesPage={repeatFeatureSummary.page}
          repeatFeaturesRequestedPage={contextRepeatPage}
          repeatFeaturesTotalPages={repeatFeatureSummary.totalPages}
          repeatFeaturesTotal={repeatFeatureSummary.total}
          repeatFeaturesLoadedCount={repeatFeatureSummary.loaded}
          onRepeatFeaturesPageChange={(nextPage) =>
            setContextRepeatPage(Math.max(1, Number(nextPage) || 1))
          }
          loading={contextLoading}
          featuresLoading={contextFeatureDataLoading}
          repeatLoading={Boolean(hasRepeatAnnotation && repeatFeatureLoading)}
          featuresError={contextFeatureError}
          repeatError={repeatFeatureError}
          onRepeatDemandChange={setRepeatDemand}
          repeatDataArrived={Boolean(repeatFeatureData)}
          genomeName={selectedGenome?.name}
          pairs={visibleResult?.pairs || EMPTY_PAIRS}
          regions={designRegions}
          coordinateOffset={coordinateOffset}
          coordinateMode={loadedSegmentActive}
          contextWindowSize={contextWindowSize}
          onContextWindowSizeChange={setContextWindowSize}
          selectedPairId={selectedPairId}
          onSelectPairId={setSelectedPairId}
        />
        <DesignProgressNotice
          designPending={designMutation.isPending}
          localSpecificityPending={specificityMutation.isPending}
          specificityPending={specificityPending}
          specificityJob={specificityJob}
        />
        <ResultsPanel
          result={visibleResult}
          isLoading={designMutation.isPending}
          isSpecificityPending={specificityPending}
          error={null}
          jobId={result?.job_id}
          templateSequence={cleaned}
          regions={designRegions}
          features={annotationFeatures}
          selectedPairId={selectedPairId}
          onSelectPairId={setSelectedPairId}
        />
      </div>
      <AlertDialog
        open={status?.type === "error"}
        title={t("status.error")}
        description={status?.message || ""}
        onClose={() => setStatus(null)}
      />
      <ConfirmDialog
        open={confirmDeleteOpen}
        title={t("genome.deleteReference")}
        description={t("genome.confirmDelete", {
          name:
            genomes.find((genome) => genome.genome_id === selectedGenomeId)
              ?.name || selectedGenomeId,
        })}
        onCancel={() => setConfirmDeleteOpen(false)}
        onConfirm={confirmRemoveGenome}
      />
      <SaveTemplateDialog
        open={saveTemplateOpen}
        onSave={saveTemplate}
        onCancel={() => setSaveTemplateOpen(false)}
        saving={saveTemplateMutation.isPending}
        t={t}
      />
    </div>
  );
}

const PARAM_LABEL_TOKENS = {
  PRIMER: "Primer",
  PAIR: "Pair",
  INTERNAL: "Internal",
  OLIGO: "Oligo",
  TM: "Tm",
  GC: "GC",
  DNA: "DNA",
  DNTP: "dNTP",
  DMSO: "DMSO",
  WT: "Weight",
  NUM: "Number",
  P5: "5′",
  P3: "3′",
};

function formatParameterLabel(name) {
  return name
    .split("_")
    .map(
      (token) =>
        PARAM_LABEL_TOKENS[token] ||
        token.charAt(0) + token.slice(1).toLowerCase(),
    )
    .join(" ");
}

function AdvancedSection({ section, control, register, language }) {
  const [open, setOpen] = useState(false);
  const contentId = "advanced-section-" + section.id;

  return (
    <div className="rounded-md border">
      <button
        type="button"
        className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm font-medium hover:bg-muted/30"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={contentId}
      >
        <span>{section.title[language] || section.title.en}</span>
        <span className="flex items-center gap-2 text-xs font-normal text-muted-foreground">
          {section.params.length}
          {open ? (
            <ChevronDown className="h-4 w-4" />
          ) : (
            <ChevronRight className="h-4 w-4" />
          )}
        </span>
      </button>
      {open && (
        <div id={contentId} className="space-y-3 border-t p-3">
          {section.params.map(([name, type]) => (
            <AdvancedParameterField
              key={name}
              name={name}
              type={type}
              control={control}
              register={register}
              language={language}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function AdvancedParameterField({ name, type, control, register, language }) {
  const help = designParamHelp(name, type, language);
  const fieldName = "global_args." + name;
  const inputId = "advanced-" + name.toLowerCase();
  const labelId = inputId + "-label";
  const helpId = inputId + "-help";
  const isNumber = type === "integer" || type === "number";
  const isJsonObject = type === "json-object";

  return (
    <div className="grid gap-1.5 rounded-md bg-muted/20 p-2.5">
      <div className="flex items-start justify-between gap-3">
        <Label id={labelId} htmlFor={inputId} className="text-xs">
          {formatParameterLabel(name)}
        </Label>
        <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-xs uppercase tracking-wide text-muted-foreground">
          {type}
        </span>
      </div>
      <code className="break-all text-xs text-muted-foreground">{name}</code>
      {type === "boolean" ? (
        <Controller
          control={control}
          name={fieldName}
          render={({ field }) => (
            <Select
              id={inputId}
              value={field.value ?? ""}
              onChange={field.onChange}
              aria-describedby={helpId}
            >
              <option value="">
                {language === "zh" ? "使用默认值" : "Use engine default"}
              </option>
              <option value="1">
                {language === "zh" ? "启用 (1)" : "Enabled (1)"}
              </option>
              <option value="0">
                {language === "zh" ? "关闭 (0)" : "Disabled (0)"}
              </option>
            </Select>
          )}
        />
      ) : isJsonObject ? (
        <Textarea
          id={inputId}
          className="mono min-h-20 text-xs"
          placeholder={help.example || "{}"}
          spellCheck={false}
          aria-describedby={helpId}
          {...register(fieldName)}
        />
      ) : (
        <Input
          id={inputId}
          type={isNumber ? "number" : "text"}
          step={
            type === "integer" ? "1" : type === "number" ? "any" : undefined
          }
          inputMode={
            isNumber || type.endsWith("-list") || type === "interval"
              ? "decimal"
              : undefined
          }
          className={type === "sequence" ? "mono" : undefined}
          placeholder={help.example}
          spellCheck={type === "sequence" ? false : undefined}
          aria-describedby={helpId}
          {...register(fieldName)}
        />
      )}
      {help.text && (
        <p
          id={helpId}
          className="text-xs leading-relaxed text-muted-foreground"
        >
          {help.text}
        </p>
      )}
    </div>
  );
}
