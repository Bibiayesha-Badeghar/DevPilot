import { useCallback, useEffect, useState } from "react";
import {
  getInvestigation,
  getInvestigationEvidence,
  getInvestigationPatch,
  getInvestigationReport,
  getInvestigationTests,
  getInvestigationTimeline,
} from "../services/api";
import type {
  EvidenceRecord,
  Investigation,
  TimelineEvent,
} from "../types/investigation";
import type { ProposedPatch } from "../types/patch";
import type {
  InvestigationReport,
  InvestigationTests,
} from "../types/verification";

export interface UseInvestigationLiveResult {
  investigation: Investigation | null;
  timeline: TimelineEvent[];
  evidence: EvidenceRecord[];
  patch: ProposedPatch | null;
  testsInfo: InvestigationTests | null;
  report: InvestigationReport | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function useInvestigationLive(
  investigationId: string | null
): UseInvestigationLiveResult {
  const [investigation, setInvestigation] = useState<Investigation | null>(null);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [evidence, setEvidence] = useState<EvidenceRecord[]>([]);
  const [patch, setPatch] = useState<ProposedPatch | null>(null);
  const [testsInfo, setTestsInfo] = useState<InvestigationTests | null>(null);
  const [report, setReport] = useState<InvestigationReport | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadSnapshot = useCallback(
    async (id: string, signal?: AbortSignal, showSpinner = false) => {
      if (showSpinner) {
        setLoading(true);
      }
      setError(null);
      try {
        const [invData, timelineData, evidenceData] = await Promise.all([
          getInvestigation(id, signal),
          getInvestigationTimeline(id, signal),
          getInvestigationEvidence(id, signal),
        ]);
        const isTerminal =
          invData.status === "completed" || invData.status === "failed";
        const [patchData, testsData, reportData] = isTerminal
          ? await Promise.all([
              getInvestigationPatch(id, signal).catch(() => null),
              getInvestigationTests(id, signal).catch(() => null),
              getInvestigationReport(id, signal).catch(() => null),
            ])
          : [null, null, null];
        setInvestigation(invData);
        setTimeline(timelineData);
        setEvidence(evidenceData);
        setPatch(patchData);
        setTestsInfo(testsData);
        setReport(reportData);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load investigation details."
        );
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!investigationId) {
      setInvestigation(null);
      setTimeline([]);
      setEvidence([]);
      setPatch(null);
      setTestsInfo(null);
      setReport(null);
      setError(null);
      return;
    }

    const controller = new AbortController();
    void loadSnapshot(investigationId, controller.signal, true);
    return () => controller.abort();
  }, [investigationId, loadSnapshot]);

  const status = investigation?.status;
  useEffect(() => {
    if (!investigationId) return;
    if (status !== "pending" && status !== "running") return;

    const timer = window.setInterval(() => {
      void loadSnapshot(investigationId, undefined, false);
    }, 800);

    return () => window.clearInterval(timer);
  }, [investigationId, status, loadSnapshot]);

  const refresh = useCallback(async () => {
    if (!investigationId) return;
    await loadSnapshot(investigationId, undefined, true);
  }, [investigationId, loadSnapshot]);

  return {
    investigation,
    timeline,
    evidence,
    patch,
    testsInfo,
    report,
    loading,
    error,
    refresh,
  };
}
