export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserPublic;
}

export interface AuthStatusResponse {
  setup_required: boolean;
}

export interface StatusCount {
  status: string;
  count: number;
}

export interface RecentActivityItem {
  id: string;
  type: string;
  title: string;
  description: string;
  timestamp: string;
}

export interface DashboardSummary {
  total_companies: number;
  total_contacts: number;
  uploaded_resumes: number;
  total_campaigns: number;
  emails_sent: number;
  failed_emails: number;
  replies_received: number;
  unread_replies: number;
  matched_conversations: number;
  unmatched_messages: number;
  interviews: number;
  response_rate: number;
  status_breakdown: StatusCount[];
  recent_activity: RecentActivityItem[];
}

export interface IntegrationItemStatus {
  key: string;
  name: string;
  configured: boolean;
  connected: boolean;
  phase: string;
  details: string;
}

export interface IntegrationsStatusResponse {
  items: IntegrationItemStatus[];
}

export interface EmailTemplateDocument {
  key: string;
  version: string;
  subject: string;
  body: string;
  sha256: string;
  immutable: boolean;
}

export interface ContactOut {
  id: string;
  company_id: string;
  name: string | null;
  role: string | null;
  email: string;
  phone: string | null;
  source: string | null;
  contact_type: string | null;
  contact_category: string | null;
  verification_evidence: string | null;
  careers_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface CompanyWithContacts {
  id: string;
  name: string;
  industry: string | null;
  location: string;
  website: string | null;
  careers_url: string | null;
  notes: string | null;
  contacts: ContactOut[];
  created_at: string;
  updated_at: string;
}

export interface CompanyListResponse {
  items: CompanyWithContacts[];
  total_companies: number;
  total_contacts: number;
}

export interface CsvValidContactItem {
  row_number: number;
  company_name: string;
  industry: string | null;
  location: string;
  email: string;
  contact_name: string | null;
  contact_role: string | null;
  contact_type: string | null;
  website: string | null;
  careers_url: string | null;
  verification_evidence: string | null;
  contact_category: string | null;
  company_exists: boolean;
}

export interface CsvIssueItem {
  row_number: number;
  company_name: string;
  raw_email: string;
  reason: string;
}

export interface CsvPreviewResponse {
  filename: string;
  detected_encoding: string;
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  duplicate_count: number;
  companies_to_create: number;
  valid_contacts: CsvValidContactItem[];
  invalid_records: CsvIssueItem[];
  duplicate_records: CsvIssueItem[];
}

export interface CsvConfirmResponse {
  companies_created: number;
  companies_matched: number;
  contacts_created: number;
  duplicates_skipped: number;
  invalid_skipped: number;
  applications_initialized: number;
}

export interface ResumeOut {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  is_default: boolean;
  storage_backend: string;
  created_at: string;
  updated_at: string;
}

export interface ResumeListResponse {
  items: ResumeOut[];
  default_resume_id: string | null;
}

export interface CampaignProgressCounts {
  total_recipients: number;
  pending: number;
  processing: number;
  sent: number;
  failed: number;
  skipped: number;
  cancelled: number;
  progress_percentage: number;
}

export interface CampaignOut {
  id: string;
  name: string;
  template_key: string;
  template_version: string;
  resume_id: string;
  resume_filename: string;
  status: string;
  total_recipients: number;
  approved_at: string | null;
  started_at: string | null;
  paused_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  progress?: CampaignProgressCounts | null;
}

export interface CampaignRecipientPreview {
  contact_id: string;
  company_id: string;
  company_name: string;
  contact_name: string | null;
  recipient_email: string;
  delivery_status: string;
  failure_kind: string | null;
  error_message: string | null;
  gmail_message_id: string | null;
  gmail_thread_id: string | null;
  sent_at: string | null;
}

export interface CampaignPreviewResponse {
  campaign: CampaignOut;
  subject: string;
  body: string;
  template_immutable: boolean;
  resume: ResumeOut;
  recipients: CampaignRecipientPreview[];
}

export interface GmailConnectionStatus {
  configured: boolean;
  connected: boolean;
  reauth_required: boolean;
  email: string | null;
  scope: string | null;
  connected_at: string | null;
  last_sync_at: string | null;
  last_test_email_at: string | null;
  last_test_email_status: string | null;
  last_test_email_error: string | null;
}

export interface OriginalApplicationContext {
  application_id: string | null;
  application_status: string | null;
  sent_at: string | null;
  received_at: string | null;
  campaign_id: string | null;
  gmail_message_id: string | null;
}

export interface ReplyAnalysisOut {
  summary: string;
  classification: string;
  sentiment: "positive" | "neutral" | "negative" | "mixed";
  priority: "high" | "medium" | "low";
  important_dates: string[];
  required_action: string;
  suggested_follow_up: string;
  suggested_application_status: string | null;
  confidence_score: number;
  provider: string;
  model: string;
  analyzed_at: string;
}

export interface AIStatusResponse {
  provider: "none" | "groq" | "gemini" | "openai_compatible";
  configured: boolean;
  enabled: boolean;
  model: string;
}

export interface IncomingMessageOut {
  id: string;
  gmail_message_id: string;
  gmail_thread_id: string;
  sender_name: string | null;
  sender_email: string;
  recipient_email: string | null;
  subject: string;
  snippet: string;
  body_text: string;
  received_at: string;
  is_read: boolean;
  matched: boolean;
  match_reason: string | null;
  company_id: string | null;
  company_name: string | null;
  contact_id: string | null;
  gmail_url: string;
  application_context: OriginalApplicationContext | null;
  ai_analysis: ReplyAnalysisOut | null;
}

export interface InboxListResponse {
  items: IncomingMessageOut[];
  total_count: number;
  unread_count: number;
  matched_count: number;
  unmatched_count: number;
}

export interface SyncInboxResponse {
  mode: string;
  messages_scanned: number;
  new_messages_ingested: number;
  matched_replies: number;
  unmatched_messages: number;
  history_id: string | null;
}

export interface WhatsAppStatusResponse {
  configured: boolean;
  enabled: boolean;
  business_phone_number_id: string | null;
  recipient_number: string | null;
  notify_unmatched: boolean;
  template_name: string;
  template_language: string;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_failure_error: string | null;
}

export interface WhatsAppNotificationOut {
  id: string;
  company_name: string | null;
  recruiter_email: string | null;
  preview_text: string;
  recipient_number: string;
  status: string;
  failure_kind: string | null;
  error_message: string | null;
  whatsapp_message_id: string | null;
  retry_count: number;
  is_test: boolean;
  created_at: string;
  sent_at: string | null;
  delivered_at: string | null;
}

export interface TestEmailResponse {
  status: string;
  recipient_email: string;
  subject: string;
  resume_filename: string;
  gmail_message_id: string;
  gmail_thread_id: string;
  sent_at: string;
}

export interface SingleRecipientSendResponse {
  campaign_id: string;
  contact_id: string;
  recipient_email: string;
  delivery_status: string;
  gmail_message_id: string | null;
  gmail_thread_id: string | null;
  error_message: string | null;
  sent_at: string | null;
}
