export function getApiBaseUrl(): string {
  // Resolve API Base URL dynamically based on running environment
  if (typeof window !== "undefined") {
    if (import.meta.env.DEV) {
      const envUrl = import.meta.env.VITE_API_BASE_URL;
      if (envUrl && envUrl.startsWith("http")) {
        return envUrl.replace(/\/$/, "");
      }
      return "http://localhost:7860";
    }
    return window.location.origin;
  }

  return "";
}

export function setApiBaseUrl(url: string) {
  // Disabled as requested: URL is fixed for all users
  void url;
}

export function getErrorMessage(err: unknown, fallback = "Đã xảy ra lỗi."): string {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  if (typeof err === "string" && err.trim()) {
    return err;
  }
  return fallback;
}

export interface HealthResponse {
  status: string;
  app: string;
  git_commit?: string;
}

export interface VoiceSampleUploadResponse {
  voice_sample_id: string;
  status: string;
  message: string;
}

export interface VoiceSampleResponse {
  id: string;
  user_id?: string | null;
  source_type: string;
  ref_text: string | null;
  duration: number | null;
  sample_rate: number | null;
  status: string;
  created_at: string;
  name: string | null;
  is_public: boolean;
  source_job_id: string | null;
  tags?: string[] | null;
  source_job_data?: Record<string, unknown> | null;
}

export interface AlignmentWord {
  word?: string;
  text?: string;
  start: number;
  end: number;
}

export interface VoiceSampleUpdateRequest {
  name?: string;
  tags?: string[];
  ref_text?: string;
  is_public?: boolean;
}

export interface VoiceDesignAttributes {
  gender?: string | null;
  age?: string | null;
  pitch?: string | null;
  style?: string | null;
  accent?: string | null;
}

export interface VoiceDesignRecommendedParams {
  speed: number;
  guidance_scale: number;
  position_temperature: number;
  class_temperature: number;
  t_shift: number;
  num_step: number;
  denoise: boolean;
  language?: string | null;
}

export interface VoiceDesignVariant {
  label: string;
  summary: string;
  instruct: string;
  attributes: VoiceDesignAttributes;
  speed: number;
  guidance_scale: number;
  position_temperature: number;
  class_temperature: number;
  preview_text: string;
}

export interface VoiceDesignAssistRequest {
  voice_request: string;
  target_language?: string;
  current_preview_text?: string;
  preserve_preview_text?: boolean;
  llm_profile_id?: string | null;
}

export interface VoiceDesignAssistResponse {
  source: "llm" | "heuristic_fallback" | string;
  llm_model?: string | null;
  profile_name?: string | null;
  instruct: string;
  attributes: VoiceDesignAttributes;
  recommended_params: VoiceDesignRecommendedParams;
  preview_text: string;
  suggested_name: string;
  suggested_slug: string;
  suggested_tags: string[];
  explanation: string;
  variants: VoiceDesignVariant[];
}

export interface VoiceDesignScriptRequest {
  voice_request?: string;
  instruct?: string;
  style_or_topic?: string;
  language?: string;
  include_paralinguistic?: boolean;
  llm_profile_id?: string | null;
}

export interface VoiceDesignScriptResponse {
  source: string;
  preview_text: string;
  language: string;
  estimated_duration: number;
  llm_model?: string | null;
}

export interface VoiceDesignLLMStatusResponse {
  is_configured: boolean;
  active_provider: string;
  active_model: string;
  active_profile_id?: string | null;
  active_profile_name: string;
  profiles: LLMProfilePublic[];
}

export interface VoiceDesignPreviewResponse {
  preview_id: string;
  job_id: string;
  status: string;
  message: string;
  instruct?: string | null;
}

export interface VoiceDesignPreviewDetail {
  id: string;
  voice_request: string;
  instruct: string;
  preview_text: string;
  preview_audio_path: string | null;
  accepted_sample_id: string | null;
  status: string;
  created_at: string;
}

export interface VoiceDesignPreviewHistoryItem {
  id: string;
  job_id?: string | null;
  voice_request: string;
  instruct: string;
  preview_text: string;
  status: string;
  progress: number;
  audio_url?: string | null;
  cdn_audio_url?: string | null;
  accepted_sample_id?: string | null;
  speed?: number;
  num_step?: number;
  guidance_scale?: number;
  position_temperature?: number;
  class_temperature?: number;
  t_shift?: number;
  language?: string | null;
  error_message?: string | null;
  created_at: string;
}

export interface AcceptPreviewResponse {
  voice_sample_id: string;
  status: string;
  message: string;
}

export interface TTSJobResponse {
  job_id: string;
  status: string;
  message: string;
  text?: string | null;
}

export interface JobStatusResponse {
  job_id: string;
  status: string;
  message: string | null;
  progress: number;
  audio_url: string | null;
  cdn_audio_url?: string | null;
  error_message: string | null;
  job_type?: string;
  text?: string;
  created_at?: string;
  started_at?: string;
  completed_at?: string;
  processing_time?: number;
  queue_time?: number;
  total_time?: number;
  params?: Record<string, unknown>;
  alignment?: AlignmentWord[] | Record<string, unknown> | null;
}

export interface ApiKeyResponse {
  id: string;
  name: string;
  key: string;
  created_at: string;
  last_used_at: string | null;
}

export interface AdminApiKeyResponse extends ApiKeyResponse {
  user_id: string;
}

export interface UserCreateRequest {
  username: string;
  email: string;
  password: string;
  is_verified?: boolean;
  is_approved?: boolean;
  is_admin?: boolean;
}

export interface UserUpdateRequest {
  username?: string;
  email?: string;
  password?: string;
  is_verified?: boolean;
  is_approved?: boolean;
  is_admin?: boolean;
}

export interface SystemSettingsResponse {
  worker_mode: string;
  allow_registration: boolean;
  require_admin_approval: boolean;
  smtp_host: string;
  smtp_port: number;
  smtp_username: string;
  smtp_password: string;
  smtp_from: string;
  kaggle_username: string;
  kaggle_key: string;
  kaggle_kernel_ref: string;
  kaggle_kernel_slug: string;
  kaggle_kernel_title: string;
  kaggle_accelerator: string;
  kaggle_timeout_seconds: number;
  kaggle_idle_timeout_seconds: number;
  kaggle_worker_dir: string;
  ui_layout: string;
  hf_token: string;
  llm_provider?: string;
  llm_api_key?: string;
  llm_model?: string;
  llm_custom_endpoint?: string;
  llm_thinking_effort?: string;
  modal_token_id?: string;
  modal_token_secret?: string;
  modal_app_name?: string;
  modal_gpu?: string;
}

export interface SystemSettingsUpdateRequest {
  worker_mode?: string;
  allow_registration?: boolean;
  require_admin_approval?: boolean;
  smtp_host?: string;
  smtp_port?: number;
  smtp_username?: string;
  smtp_password?: string;
  smtp_from?: string;
  kaggle_username?: string;
  kaggle_key?: string;
  kaggle_kernel_ref?: string;
  kaggle_kernel_slug?: string;
  kaggle_kernel_title?: string;
  kaggle_accelerator?: string;
  kaggle_timeout_seconds?: number;
  kaggle_idle_timeout_seconds?: number;
  kaggle_worker_dir?: string;
  ui_layout?: string;
  hf_token?: string;
  llm_provider?: string;
  llm_api_key?: string;
  llm_model?: string;
  llm_custom_endpoint?: string;
  llm_thinking_effort?: string;
  modal_token_id?: string;
  modal_token_secret?: string;
  modal_app_name?: string;
  modal_gpu?: string;
}

export interface PaginatedJobsResponse {
  items: JobStatusResponse[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LLMProfilePublic {
  id: string;
  name: string;
  provider: string;
  model: string;
  thinking_effort: string;
  is_active: boolean;
  last_test_status: string;
}

export interface LLMProfile extends LLMProfilePublic {
  api_key?: string;
  custom_endpoint?: string;
  last_test_message?: string;
  last_tested_at?: string;
  created_at: string;
  updated_at: string;
}

export interface LLMProfileCreateRequest {
  name: string;
  provider?: string;
  api_key?: string;
  model?: string;
  custom_endpoint?: string;
  thinking_effort?: string;
  is_active?: boolean;
}

export interface LLMProfileUpdateRequest {
  name?: string;
  provider?: string;
  api_key?: string;
  model?: string;
  custom_endpoint?: string;
  thinking_effort?: string;
  is_active?: boolean;
}

export interface TestLLMProfileResponse {
  status: string;
  message: string;
  latency_ms?: number;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  
  const token = localStorage.getItem("VITE_JWT_TOKEN");
  const headers = new Headers(options?.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  
  const newOptions = {
    ...options,
    headers
  };
  
  const response = await fetch(url, newOptions);
  
  if (!response.ok) {
    if (response.status === 401 && token && !path.startsWith("/v1/auth/login")) {
      localStorage.removeItem("VITE_JWT_TOKEN");
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("omnivoice:unauthorized"));
      }
    }
    let errorDetail: string;
    try {
      const errData = (await response.json()) as { detail?: string };
      errorDetail = errData.detail || response.statusText;
    } catch {
      errorDetail = response.statusText;
    }
    throw new Error(errorDetail || `HTTP error! Status: ${response.status}`);
  }
  
  return response.json() as Promise<T>;
}

export interface OmniVoiceParams {
  denoise?: boolean;
  guidance_scale?: number;
  t_shift?: number;
  position_temperature?: number;
  class_temperature?: number;
  layer_penalty_factor?: number;
  duration?: number;
  preprocess_prompt?: boolean;
  postprocess_output?: boolean;
  audio_chunk_duration?: number;
  audio_chunk_threshold?: number;
  with_alignment?: boolean;
  language?: string;
  pad_duration?: number;
  fade_duration?: number;
  normalize_text?: boolean;
}

export const api = {
  getApiBaseUrl,
  setApiBaseUrl,

  getHealth: async (): Promise<HealthResponse> => {
    return request<HealthResponse>("/v1/health");
  },
  
  uploadVoiceSample: async (file: File, refText?: string, name?: string, customId?: string): Promise<VoiceSampleUploadResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    if (refText) {
      formData.append("ref_text", refText);
    }
    if (name) {
      formData.append("name", name);
    }
    if (customId) {
      formData.append("custom_id", customId);
    }
    
    return request<VoiceSampleUploadResponse>("/v1/voice-samples", {
      method: "POST",
      body: formData,
    });
  },
  
  getVoiceDesignLlmStatus: async (): Promise<VoiceDesignLLMStatusResponse> => {
    return request<VoiceDesignLLMStatusResponse>(`/v1/voice-design/llm-status?t=${Date.now()}`);
  },

  assistVoiceDesign: async (payload: VoiceDesignAssistRequest): Promise<VoiceDesignAssistResponse> => {
    return request<VoiceDesignAssistResponse>("/v1/voice-design/assist", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  generateVoiceDesignScript: async (payload: VoiceDesignScriptRequest): Promise<VoiceDesignScriptResponse> => {
    return request<VoiceDesignScriptResponse>("/v1/voice-design/generate-script", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  listVoiceDesignPreviews: async (limit = 15): Promise<VoiceDesignPreviewHistoryItem[]> => {
    return request<VoiceDesignPreviewHistoryItem[]>(`/v1/voice-design/previews?limit=${limit}&t=${Date.now()}`);
  },

  deleteVoiceDesignPreview: async (previewId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/voice-design/previews/${previewId}`, {
      method: "DELETE",
    });
  },

  createVoiceDesignPreview: async (
    voiceRequest: string,
    previewText: string,
    speed?: number,
    numStep?: number,
    params?: OmniVoiceParams,
    extra?: { instruct?: string; use_llm?: boolean; llm_profile_id?: string | null }
  ): Promise<VoiceDesignPreviewResponse> => {
    return request<VoiceDesignPreviewResponse>("/v1/voice-design/previews", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ 
        voice_request: voiceRequest, 
        preview_text: previewText,
        speed: speed !== undefined ? speed : 1.0,
        num_step: numStep !== undefined ? numStep : 32,
        instruct: extra?.instruct || undefined,
        use_llm: extra?.use_llm !== undefined ? extra.use_llm : true,
        llm_profile_id: extra?.llm_profile_id || undefined,
        ...params
      }),
    });
  },
  
  getPreviewInfo: async (previewId: string): Promise<VoiceDesignPreviewDetail> => {
    return request<VoiceDesignPreviewDetail>(`/v1/voice-design/previews/${previewId}?t=${Date.now()}`);
  },
  
  acceptPreview: async (
    previewId: string,
    payload?: { name?: string; tags?: string[]; is_public?: boolean; custom_id?: string }
  ): Promise<AcceptPreviewResponse> => {
    return request<AcceptPreviewResponse>(`/v1/voice-design/previews/${previewId}/accept`, {
      method: "POST",
      headers: payload ? { "Content-Type": "application/json" } : undefined,
      body: payload ? JSON.stringify(payload) : undefined,
    });
  },
  
  createTTSJob: async (mode: string, text: string, voiceSampleId?: string, instruct?: string, speed?: number, numStep?: number, params?: OmniVoiceParams, refText?: string): Promise<TTSJobResponse> => {
    return request<TTSJobResponse>("/v1/tts/jobs", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        mode,
        text,
        voice_sample_id: voiceSampleId || null,
        ref_text: refText || null,
        instruct: instruct || null,
        speed: speed !== undefined ? speed : 1.0,
        num_step: numStep !== undefined ? numStep : 32,
        ...params
      }),
    });
  },
  
  createASRJob: async (file: File): Promise<TTSJobResponse> => {
    const formData = new FormData();
    formData.append("file", file);
    return request<TTSJobResponse>("/v1/asr", {
      method: "POST",
      body: formData,
    });
  },

  getASRAudioUrl: (jobId: string): string => {
    const token = localStorage.getItem("VITE_JWT_TOKEN");
    const baseUrl = getApiBaseUrl();
    const qs = token ? `?token=${encodeURIComponent(token)}` : "";
    return `${baseUrl}/v1/asr/jobs/${encodeURIComponent(jobId)}/audio${qs}`;
  },
  
  getJobStatus: async (jobId: string): Promise<JobStatusResponse> => {
    return request<JobStatusResponse>(`/v1/jobs/${jobId}?t=${Date.now()}`);
  },
  
  listJobs: async (params?: {
    page?: number;
    page_size?: number;
    job_type?: string;
    status_filter?: string;
    search?: string;
  }): Promise<PaginatedJobsResponse> => {
    const query = new URLSearchParams();
    query.set("page", String(params?.page || 1));
    query.set("page_size", String(params?.page_size || 15));
    if (params?.job_type && params.job_type !== "all") query.set("job_type", params.job_type);
    if (params?.status_filter && params.status_filter !== "all") query.set("status_filter", params.status_filter);
    if (params?.search && params.search.trim()) query.set("search", params.search.trim());
    query.set("t", String(Date.now()));

    return request<PaginatedJobsResponse>(`/v1/jobs?${query.toString()}`);
  },

  deleteJob: async (jobId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/jobs/${jobId}`, {
      method: "DELETE",
    });
  },

  getSettings: async (): Promise<SystemSettings> => {
    return request<SystemSettings>(`/v1/settings?t=${Date.now()}`);
  },

  updateSettings: async (payload: SettingsUpdateRequest): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/settings", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  listLlmProfiles: async (): Promise<LLMProfile[]> => {
    return request<LLMProfile[]>("/v1/admin/llm-profiles");
  },

  createLlmProfile: async (payload: LLMProfileCreateRequest): Promise<LLMProfile> => {
    return request<LLMProfile>("/v1/admin/llm-profiles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  updateLlmProfile: async (profileId: string, payload: LLMProfileUpdateRequest): Promise<LLMProfile> => {
    return request<LLMProfile>(`/v1/admin/llm-profiles/${profileId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  deleteLlmProfile: async (profileId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/admin/llm-profiles/${profileId}`, {
      method: "DELETE",
    });
  },

  activateLlmProfile: async (profileId: string): Promise<LLMProfile> => {
    return request<LLMProfile>(`/v1/admin/llm-profiles/${profileId}/activate`, {
      method: "POST",
    });
  },

  testLlmProfile: async (profileId: string): Promise<TestLLMProfileResponse> => {
    return request<TestLLMProfileResponse>(`/v1/admin/llm-profiles/${profileId}/test`, {
      method: "POST",
    });
  },

  testKaggleConnection: async (): Promise<{ success: boolean; message: string }> => {
    return request<{ success: boolean; message: string }>("/v1/settings/test-kaggle", {
      method: "POST",
    });
  },

  pushNotebook: async (): Promise<{ success: boolean; message: string; url?: string }> => {
    return request<{ success: boolean; message: string; url?: string }>("/v1/settings/push-notebook", {
      method: "POST",
    });
  },

  testModalConnection: async (): Promise<{ success: boolean; deployed?: boolean; message: string }> => {
    return request<{ success: boolean; deployed?: boolean; message: string }>("/v1/settings/test-modal", {
      method: "POST",
    });
  },

  deployModalWorker: async (): Promise<{ success: boolean; message: string; url?: string; app_name?: string; gpu?: string }> => {
    return request<{ success: boolean; message: string; url?: string; app_name?: string; gpu?: string }>("/v1/settings/deploy-modal", {
      method: "POST",
    });
  },

  login: async (username: string, password: string): Promise<{ access_token: string; token_type: string }> => {
    return request<{ access_token: string; token_type: string }>("/v1/auth/login", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ username, password }),
    });
  },

  register: async (username: string, password: string, email: string): Promise<{ status: string; message: string; debug_code?: string }> => {
    return request<{ status: string; message: string; debug_code?: string }>("/v1/auth/register", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ username, password, email }),
    });
  },

  verifyEmail: async (username: string, code: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/auth/verify-email", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ username, code }),
    });
  },

  resendCode: async (username: string): Promise<{ status: string; message: string; debug_code?: string }> => {
    return request<{ status: string; message: string; debug_code?: string }>("/v1/auth/resend-code", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ username }),
    });
  },

  oauthMock: async (email: string, username: string, oauthProvider: string, oauthId: string): Promise<{ access_token: string; token_type: string }> => {
    return request<{ access_token: string; token_type: string }>("/v1/auth/oauth/mock", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email, username, oauth_provider: oauthProvider, oauth_id: oauthId }),
    });
  },

  oauthLogin: async (provider: string, redirectUri: string): Promise<{ auth_url: string; state?: string }> => {
    return request<{ auth_url: string; state?: string }>(`/v1/auth/oauth/login/${provider}?redirect_uri=${encodeURIComponent(redirectUri)}`);
  },

  oauthCallback: async (provider: string, code: string, redirectUri: string, state?: string): Promise<{ access_token: string; token_type: string }> => {
    const stateParam = state ? `&state=${encodeURIComponent(state)}` : "";
    return request<{ access_token: string; token_type: string }>(`/v1/auth/oauth/callback/${provider}?code=${encodeURIComponent(code)}&redirect_uri=${encodeURIComponent(redirectUri)}${stateParam}`);
  },

  getMe: async (): Promise<UserMeResponse> => {
    return request<UserMeResponse>(`/v1/auth/me?t=${Date.now()}`);
  },

  // Multi-API Keys (User side)
  getUserApiKeys: async (): Promise<ApiKeyResponse[]> => {
    return request<ApiKeyResponse[]>("/v1/auth/apikeys");
  },

  createUserApiKey: async (name: string): Promise<ApiKeyResponse> => {
    return request<ApiKeyResponse>("/v1/auth/apikeys", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name }),
    });
  },

  deleteUserApiKey: async (keyId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/auth/apikeys/${keyId}`, {
      method: "DELETE",
    });
  },

  // Deprecated single API key calls
  generateApiKey: async (): Promise<{ status: string; message: string; api_key: string }> => {
    return request<{ status: string; message: string; api_key: string }>("/v1/auth/apikey", {
      method: "POST",
    });
  },

  revokeApiKey: async (): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/auth/apikey", {
      method: "DELETE",
    });
  },

  // Admin Portal endpoints
  getAdminUsers: async (): Promise<UserAdminResponse[]> => {
    return request<UserAdminResponse[]>("/v1/admin/users");
  },

  adminCreateUser: async (payload: UserCreateRequest): Promise<UserAdminResponse> => {
    return request<UserAdminResponse>("/v1/admin/users", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  adminUpdateUser: async (userId: string, payload: UserUpdateRequest): Promise<UserAdminResponse> => {
    return request<UserAdminResponse>(`/v1/admin/users/${userId}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  // Deprecated simple update
  updateUser: async (userId: string, isVerified?: boolean, isAdmin?: boolean): Promise<UserAdminResponse> => {
    return request<UserAdminResponse>(`/v1/admin/users/${userId}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ is_verified: isVerified, is_admin: isAdmin }),
    });
  },

  deleteUser: async (userId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/admin/users/${userId}`, {
      method: "DELETE",
    });
  },

  adminGetUserApiKeys: async (userId: string): Promise<AdminApiKeyResponse[]> => {
    return request<AdminApiKeyResponse[]>(`/v1/admin/users/${userId}/apikeys`);
  },

  adminCreateUserApiKey: async (userId: string, name: string): Promise<AdminApiKeyResponse> => {
    return request<AdminApiKeyResponse>(`/v1/admin/users/${userId}/apikeys`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name }),
    });
  },

  adminDeleteApiKey: async (keyId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/admin/apikeys/${keyId}`, {
      method: "DELETE",
    });
  },

  adminGetSystemSettings: async (): Promise<SystemSettingsResponse> => {
    return request<SystemSettingsResponse>("/v1/admin/settings");
  },

  adminUpdateSystemSettings: async (payload: SystemSettingsUpdateRequest): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/admin/settings", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  scanLlmModels: async (provider?: string, apiKey?: string, customEndpoint?: string, profileId?: string): Promise<{ status: string; models: string[]; count: number }> => {
    return request<{ status: string; models: string[]; count: number }>("/v1/admin/llm/scan-models", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        provider: provider || "gemini",
        api_key: apiKey || null,
        custom_endpoint: customEndpoint || null,
        profile_id: profileId || null,
      }),
    });
  },

  getAdminStats: async (): Promise<AdminStatsResponse> => {
    return request<AdminStatsResponse>("/v1/admin/stats");
  },

  getAdminLogs: async (statusCode?: number): Promise<ApiLogResponse[]> => {
    const url = statusCode !== undefined ? `/v1/admin/logs?status_code=${statusCode}` : "/v1/admin/logs";
    return request<ApiLogResponse[]>(url);
  },

  listVoiceSamples: async (tag?: string): Promise<VoiceSampleResponse[]> => {
    const params = tag ? `?tag=${encodeURIComponent(tag)}` : "";
    return request<VoiceSampleResponse[]>(`/v1/voice-samples${params}`);
  },

  getVoiceSampleAudioUrl: (voiceSampleId: string): string => {
    const token = localStorage.getItem("VITE_JWT_TOKEN");
    const baseUrl = getApiBaseUrl();
    const qs = token ? `?token=${encodeURIComponent(token)}` : "";
    return `${baseUrl}/v1/voice-samples/${encodeURIComponent(voiceSampleId)}/audio${qs}`;
  },

  saveFavoriteVoice: async (payload: { job_id?: string; preview_id?: string; name: string; is_public: boolean; ref_text: string; custom_id?: string; tags?: string[] }): Promise<VoiceSampleUploadResponse> => {
    return request<VoiceSampleUploadResponse>("/v1/voice-samples/save-favorite", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  updateVoiceSample: async (voiceSampleId: string, payload: VoiceSampleUpdateRequest): Promise<VoiceSampleResponse> => {
    return request<VoiceSampleResponse>(`/v1/voice-samples/${voiceSampleId}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  },

  deleteVoiceSample: async (voiceSampleId: string): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/voice-samples/${voiceSampleId}`, {
      method: "DELETE",
    });
  },

  createDubbingJob: async (
    file?: File,
    youtubeUrl?: string,
    targetLanguage?: string,
    uploadedJobId?: string,
    llmProfileId?: string,
    extra?: {
      preferredQuality?: string;
      videoTitle?: string;
      videoThumbnail?: string;
      videoDuration?: number;
      voiceMode?: string;
      voiceSampleId?: string;
      enableSeparation?: boolean;
    }
  ): Promise<VideoDubbingJobResponse> => {
    const formData = new FormData();
    if (file) formData.append("file", file);
    if (youtubeUrl) formData.append("youtube_url", youtubeUrl);
    if (uploadedJobId) formData.append("uploaded_job_id", uploadedJobId);
    if (llmProfileId) formData.append("llm_profile_id", llmProfileId);
    if (extra?.preferredQuality) formData.append("preferred_quality", extra.preferredQuality);
    if (extra?.videoTitle) formData.append("video_title", extra.videoTitle);
    if (extra?.videoThumbnail) formData.append("video_thumbnail", extra.videoThumbnail);
    if (extra?.videoDuration !== undefined) formData.append("video_duration", String(extra.videoDuration));
    if (extra?.voiceMode) formData.append("voice_mode", extra.voiceMode);
    if (extra?.voiceSampleId) formData.append("voice_sample_id", extra.voiceSampleId);
    if (extra?.enableSeparation !== undefined) formData.append("enable_separation", String(extra.enableSeparation));
    formData.append("target_language", targetLanguage || "Vietnamese");
    
    const savedOauth = localStorage.getItem("youtube_oauth_token");
    if (savedOauth) {
      formData.append("oauth_token", savedOauth);
    }

    return request<VideoDubbingJobResponse>("/v1/video-dubbing", {
      method: "POST",
      body: formData,
    });
  },

  getYouTubeVideoInfo: async (url: string): Promise<YouTubeVideoInfo> => {
    return request<YouTubeVideoInfo>("/v1/video-dubbing/youtube/info", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
  },

  preDownloadYouTubeVideo: async (
    url: string,
    preferredQuality = "1080p",
    targetLanguage = "Vietnamese"
  ): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>("/v1/video-dubbing/youtube/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url,
        preferred_quality: preferredQuality,
        target_language: targetLanguage,
      }),
    });
  },

  cancelDubbingJob: async (jobId: string): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}/cancel`, {
      method: "POST",
    });
  },

  retryDubbingJob: async (
    jobId: string,
    params?: { preferred_quality?: string; download_only?: boolean }
  ): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params || {}),
    });
  },

  getYouTubeBridgeStatus: async (): Promise<{
    configured: boolean;
    server_mode: boolean;
    enabled: boolean;
    bridge_url?: string | null;
    r2_gateway_url?: string | null;
    bridge_online: boolean;
    bridge_latency_ms: number;
    bridge_detail: string;
    r2_online: boolean;
    r2_latency_ms: number;
    r2_detail: string;
  }> => {
    return request("/v1/video-dubbing/bridge-status");
  },

  testYouTubeConnection: async (url?: string): Promise<{
    status: "success" | "error";
    latency_ms: number;
    title?: string | null;
    available_qualities?: string[];
    cookie_status?: { has_cookies: boolean; is_authenticated?: boolean; cookie_count?: number };
    oauth_connected?: boolean;
    proxy_count?: number;
    bridge?: {
      configured: boolean;
      bridge_online: boolean;
      bridge_detail: string;
      r2_online: boolean;
      r2_detail: string;
    };
    message: string;
  }> => {
    return request("/v1/video-dubbing/test-youtube", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(url ? { url } : {}),
    });
  },

  uploadDubbingVideo: async (file: File, onProgress: (progress: number) => void, signal?: AbortSignal): Promise<VideoDubbingJobResponse> => {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const url = `${getApiBaseUrl()}/v1/video-dubbing/upload`;
      
      xhr.open("POST", url, true);

      if (signal) {
        if (signal.aborted) {
          reject(new Error("Đã hủy tải video lên."));
          return;
        }
        signal.addEventListener("abort", () => {
          xhr.abort();
        }, { once: true });
      }
      
      xhr.onabort = () => {
        reject(new Error("Đã hủy tải video lên."));
      };
      
      // Add Authorization header if token exists
      const token = localStorage.getItem("VITE_JWT_TOKEN");
      if (token) {
        xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      }
      
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) {
          const percentComplete = Math.round((event.loaded / event.total) * 100);
          onProgress(percentComplete);
        }
      };
      
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            const res = JSON.parse(xhr.responseText) as VideoDubbingJobResponse;
            resolve(res);
          } catch {
            reject(new Error("Không thể phân tích phản hồi từ server."));
          }
        } else {
          let errorMsg = "Tải video lên thất bại.";
          try {
            const errData = JSON.parse(xhr.responseText) as { detail?: string };
            errorMsg = errData.detail || errorMsg;
          } catch {
            errorMsg = xhr.statusText || errorMsg;
          }
          reject(new Error(errorMsg));
        }
      };
      
      xhr.onerror = () => {
        reject(new Error("Lỗi kết nối mạng khi tải video lên."));
      };
      
      const formData = new FormData();
      formData.append("file", file);
      xhr.send(formData);
    });
  },

  getDubbingCookieStatus: async (): Promise<{
    has_cookies: boolean;
    is_authenticated?: boolean;
    cookie_count?: number;
    size_bytes?: number;
    path?: string;
    modified_at?: number | null;
  }> => {
    return request("/v1/video-dubbing/cookie-status");
  },

  uploadDubbingCookies: async (file?: File, cookieText?: string): Promise<{
    status: string;
    message: string;
    size_bytes: number;
    cookie_count?: number;
    is_authenticated?: boolean;
  }> => {
    const formData = new FormData();
    if (file) formData.append("file", file);
    if (cookieText) formData.append("cookie_text", cookieText);
    return request("/v1/video-dubbing/upload-cookies", {
      method: "POST",
      body: formData,
    });
  },

  deleteDubbingCookies: async (): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/video-dubbing/delete-cookies", {
      method: "DELETE",
    });
  },

  getYouTubeOAuthStatus: async (): Promise<{ connected: boolean; expires_at?: number; token_type?: string }> => {
    return request<{ connected: boolean; expires_at?: number; token_type?: string }>("/v1/video-dubbing/oauth/status");
  },

  startYouTubeOAuth: async (): Promise<{ user_code: string; device_code: string; verification_url: string; interval: number; expires_in: number }> => {
    return request<{ user_code: string; device_code: string; verification_url: string; interval: number; expires_in: number }>("/v1/video-dubbing/oauth/start", {
      method: "POST",
    });
  },

  pollYouTubeOAuth: async (deviceCode: string): Promise<{ status: "success" | "pending" | "error"; message?: string; error?: string; token_data?: Record<string, unknown> }> => {
    return request<{ status: "success" | "pending" | "error"; message?: string; error?: string; token_data?: Record<string, unknown> }>("/v1/video-dubbing/oauth/poll", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device_code: deviceCode }),
    });
  },

  syncYouTubeOAuth: async (tokenData: Record<string, unknown>): Promise<{ status: string; connected: boolean }> => {
    return request<{ status: string; connected: boolean }>("/v1/video-dubbing/oauth/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token_data: tokenData }),
    });
  },

  listDubbingLlmProfiles: async (): Promise<LLMProfilePublic[]> => {
    return request<LLMProfilePublic[]>("/v1/video-dubbing/llm-profiles");
  },

  fetchProtectedAudioBlobUrl: async (url: string): Promise<{ blobUrl: string; isObjectUrl: boolean }> => {
    const isDirect =
      url.startsWith("blob:") ||
      url.startsWith("data:") ||
      url.includes("huggingface.co/datasets");
    if (isDirect) {
      return { blobUrl: url, isObjectUrl: false };
    }
    const token = localStorage.getItem("VITE_JWT_TOKEN");
    const headers: HeadersInit = {};
    if ((token && !url.startsWith("http")) || (token && url.startsWith(getApiBaseUrl() || window.location.origin))) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const response = await fetch(url, { headers });
    if (!response.ok) {
      throw new Error(`Không thể tải tệp âm thanh (HTTP ${response.status}).`);
    }
    const blob = await response.blob();
    return { blobUrl: URL.createObjectURL(blob), isObjectUrl: true };
  },

  disconnectYouTubeOAuth: async (): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/video-dubbing/oauth/disconnect", {
      method: "DELETE",
    });
  },

  getYouTubeProxyStatus: async (): Promise<{ is_configured: boolean; proxy?: string }> => {
    return request<{ is_configured: boolean; proxy?: string }>("/v1/video-dubbing/proxy-status");
  },

  setYouTubeProxy: async (proxyUrl: string): Promise<{ status: string; message: string; proxy?: string }> => {
    return request<{ status: string; message: string; proxy?: string }>("/v1/video-dubbing/set-proxy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ proxy_url: proxyUrl }),
    });
  },

  testYouTubeProxy: async (proxyUrl: string): Promise<{ status: "success" | "error"; message: string; ip?: string; country?: string; city?: string; org?: string }> => {
    return request<{ status: "success" | "error"; message: string; ip?: string; country?: string; city?: string; org?: string }>("/v1/video-dubbing/test-proxy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ proxy_url: proxyUrl }),
    });
  },

  deleteYouTubeProxy: async (): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>("/v1/video-dubbing/delete-proxy", {
      method: "DELETE",
    });
  },

  getProxyPool: async (): Promise<{
    count: number;
    proxies: Array<{ hash: string; masked: string; scheme: string; host: string; port: string; has_auth: boolean }>;
    primary?: { hash: string; masked: string; scheme: string; host: string; port: string; has_auth: boolean };
  }> => {
    return request("/v1/video-dubbing/proxy-pool");
  },

  addProxyPool: async (rawText: string): Promise<{
    status: string;
    count: number;
    proxies: Array<{ hash: string; masked: string; scheme: string; host: string; port: string; has_auth: boolean }>;
    message: string;
  }> => {
    return request("/v1/video-dubbing/proxy-pool/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text: rawText }),
    });
  },

  testAllProxiesInPool: async (): Promise<{
    count: number;
    results: Array<{
      hash: string;
      masked: string;
      status: "online" | "offline";
      latency_ms: number;
      ip?: string;
      country?: string;
      city?: string;
      org?: string;
      message: string;
    }>;
  }> => {
    return request("/v1/video-dubbing/proxy-pool/test-all", {
      method: "POST",
    });
  },

  deleteProxyFromPool: async (proxyHash: string): Promise<{
    status: string;
    count: number;
    proxies: Array<{ hash: string; masked: string; scheme: string; host: string; port: string; has_auth: boolean }>;
    message: string;
  }> => {
    return request(`/v1/video-dubbing/proxy-pool/${proxyHash}`, {
      method: "DELETE",
    });
  },

  clearProxyPool: async (): Promise<{ status: string; count: number; proxies: []; message: string }> => {
    return request("/v1/video-dubbing/proxy-pool", {
      method: "DELETE",
    });
  },

  getDubbingJobLog: async (jobId: string): Promise<{ log: string }> => {
    return request<{ log: string }>(`/v1/video-dubbing/jobs/${jobId}/log?t=${Date.now()}`);
  },

  getDubbingJob: async (jobId: string): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}?t=${Date.now()}`);
  },

  listDubbingJobs: async (page = 1, pageSize = 50, status?: string): Promise<VideoDubbingJobListResponse> => {
    let url = `/v1/video-dubbing/jobs?page=${page}&page_size=${pageSize}&t=${Date.now()}`;
    if (status && status !== "all") {
      url += `&status=${encodeURIComponent(status)}`;
    }
    return request<VideoDubbingJobListResponse>(url);
  },

  deleteDubbingJob: async (jobId: string): Promise<{ status: string; message: string; id: string }> => {
    return request<{ status: string; message: string; id: string }>(`/v1/video-dubbing/jobs/${jobId}`, {
      method: "DELETE",
    });
  },

  retryDubbingTranslation: async (
    jobId: string,
    params?: { llm_profile_id?: string; target_language?: string; force_fallback?: boolean }
  ): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}/retry-translation`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(params || {}),
    });
  },

  updateDubbingSubtitles: async (jobId: string, originalSubtitles?: SubtitleSegment[], translatedSubtitles?: SubtitleSegment[]): Promise<{ status: string; message: string }> => {
    return request<{ status: string; message: string }>(`/v1/video-dubbing/jobs/${jobId}/subtitles`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        original_subtitles: originalSubtitles || null,
        translated_subtitles: translatedSubtitles || null
      }),
    });
  },

  finalizeDubbingJob: async (
    jobId: string,
    vocalsVolume?: number,
    bgmVolume?: number,
    voiceMode?: string,
    voiceSampleId?: string
  ): Promise<{ status: string; message: string }> => {
    const formData = new FormData();
    if (vocalsVolume !== undefined) formData.append("vocals_volume", String(vocalsVolume));
    if (bgmVolume !== undefined) formData.append("bgm_volume", String(bgmVolume));
    if (voiceMode) formData.append("voice_mode", voiceMode);
    if (voiceSampleId !== undefined) formData.append("voice_sample_id", voiceSampleId);
    return request<{ status: string; message: string }>(`/v1/video-dubbing/jobs/${jobId}/finalize`, {
      method: "POST",
      body: formData,
    });
  },

  reEditDubbingJob: async (jobId: string): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}/re-edit`, {
      method: "POST",
    });
  },

  shortenSubtitle: async (
    jobId: string,
    payload: {
      segment_id: number;
      text: string;
      target_duration: number;
      target_language?: string;
      original_text?: string;
      llm_profile_id?: string;
    }
  ): Promise<{
    segment_id: number;
    original_text?: string;
    shortened_text: string;
    estimated_duration: number;
    target_duration: number;
  }> => {
    return request(`/v1/video-dubbing/jobs/${jobId}/shorten-subtitle`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  remixDubbingAudio: async (
    jobId: string,
    payload: { vocals_volume?: number; bgm_volume?: number }
  ): Promise<{ status: string; message: string; output_video_url?: string; vocals_volume?: number; bgm_volume?: number }> => {
    return request(`/v1/video-dubbing/jobs/${jobId}/remix`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  reseparateDubbingAudio: async (jobId: string): Promise<VideoDubbingJobResponse> => {
    return request<VideoDubbingJobResponse>(`/v1/video-dubbing/jobs/${jobId}/re-separate`, {
      method: "POST",
    });
  },

  getDubbingFileUrl: (
    jobId: string,
    type: 'video' | 'vocals' | 'bgm' | 'output' | 'dubbed-audio',
    download = false,
    preview = false,
    cacheBust?: number | string
  ): string => {
    const token = localStorage.getItem("VITE_JWT_TOKEN");
    const baseUrl = getApiBaseUrl();
    const params = new URLSearchParams();
    if (token) params.set("token", token);
    if (download) params.set("download", "1");
    if (preview) params.set("preview", "1");
    if (cacheBust !== undefined && cacheBust !== null && cacheBust !== "") {
      params.set("v", String(cacheBust));
    }
    const qs = params.toString();
    return `${baseUrl}/v1/video-dubbing/jobs/${encodeURIComponent(jobId)}/${type}${qs ? `?${qs}` : ""}`;
  },
};

export interface UserMeResponse {
  id: string;
  username: string;
  email: string | null;
  is_verified: boolean;
  is_admin: boolean;
  has_api_key: boolean;
  api_key: string | null;
  created_at: string;
}

export interface UserAdminResponse {
  id: string;
  username: string;
  email: string | null;
  is_verified: boolean;
  is_approved: boolean;
  is_admin: boolean;
  oauth_provider: string | null;
  created_at: string;
}

export interface AdminStatsResponse {
  total_users: number;
  verified_users: number;
  active_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  total_api_calls: number;
}

export interface ApiLogResponse {
  id: string;
  user_id: string | null;
  username: string | null;
  endpoint: string;
  method: string;
  status_code: number;
  ip_address: string | null;
  duration_ms: number;
  created_at: string;
}

export interface SystemSettings {
  kaggle_username: string;
  kaggle_key_configured: boolean;
  kaggle_kernel_ref: string;
  kaggle_kernel_slug: string;
  kaggle_kernel_title: string;
  kaggle_accelerator: string;
  kaggle_timeout_seconds: number;
  kaggle_worker_dir: string;
  worker_mode: string;
  ui_layout: string;
  modal_token_id?: string;
  modal_token_secret_configured?: boolean;
  modal_app_name?: string;
  modal_gpu?: string;
}

export interface SettingsUpdateRequest {
  kaggle_username?: string;
  kaggle_key?: string;
  kaggle_kernel_ref?: string;
  kaggle_kernel_slug?: string;
  kaggle_kernel_title?: string;
  kaggle_accelerator?: string;
  kaggle_timeout_seconds?: number;
  kaggle_worker_dir?: string;
  worker_mode?: string;
  modal_token_id?: string;
  modal_token_secret?: string;
  modal_app_name?: string;
  modal_gpu?: string;
}

export interface SubtitleSegment {
  id: number;
  start: number;
  end: number;
  text: string;
}

export interface YouTubeVideoInfo {
  video_id: string;
  canonical_url: string;
  title: string;
  channel?: string | null;
  duration?: number | null;
  thumbnail_url?: string | null;
  available_qualities: string[];
  is_live: boolean;
}

export interface VideoDubbingJobResponse {
  id: string;
  status: string;
  progress: number;
  message: string | null;
  source_type: string;
  source_url: string | null;
  video_title?: string | null;
  video_thumbnail?: string | null;
  video_duration?: number | null;
  preferred_quality?: string | null;
  has_source_video?: boolean;
  target_language: string;
  voice_mode?: string | null;
  voice_sample_id?: string | null;
  llm_profile_id?: string | null;
  enable_separation?: boolean;
  original_subtitles: SubtitleSegment[] | null;
  translated_subtitles: SubtitleSegment[] | null;
  vocals_audio_path: string | null;
  bgm_audio_path: string | null;
  vocals_volume?: number;
  bgm_volume?: number;
  output_video_url: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface VideoDubbingJobListResponse {
  total: number;
  page: number;
  page_size: number;
  jobs: VideoDubbingJobResponse[];
}

