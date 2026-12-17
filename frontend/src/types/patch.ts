export type PatchStatus =
  | "pending_approval"
  | "approved_applied"
  | "rejected"
  | "rolled_back"
  | "not_available";

export interface ProposedPatch {
  id: string;
  investigation_id: string;
  status: PatchStatus;
  file_path: string | null;
  original_code: string;
  proposed_code: string;
  unified_diff: string;
  original_sha256: string;
  explanation: string;
  supporting_evidence: string[];
  potential_risks: string[];
  generation_mode: string;
  decision_note: string | null;
  backup_available: boolean;
  created_at: string;
  updated_at: string;
  applied_at: string | NoneOrNull;
  rolled_back_at: string | NoneOrNull;
}

type NoneOrNull = null;
