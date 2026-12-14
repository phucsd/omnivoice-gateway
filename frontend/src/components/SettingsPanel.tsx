import React, { useState, useEffect, useRef } from "react";
import { Settings, X, HelpCircle, ExternalLink, Zap, Server } from "lucide-react";
import { api, getErrorMessage, type SettingsUpdateRequest, type SystemSettings } from "../api/client";

interface SettingsPanelProps {
  isOpen: boolean;
  onClose: () => void;
  onStatusChange?: (status: "unconfigured" | "connected" | "error") => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({ isOpen, onClose, onStatusChange }) => {
  const [config, setConfig] = useState<SystemSettings | null>(null);
  const [providerTab, setProviderTab] = useState<"modal" | "kaggle">("modal");

  // Worker mode
  const [workerMode, setWorkerMode] = useState<string>("modal");

  // Kaggle fields
  const [username, setUsername] = useState("");
  const [key, setKey] = useState("");

  // Modal fields
  const [modalTokenId, setModalTokenId] = useState("");
  const [modalTokenSecret, setModalTokenSecret] = useState("");
  const [modalGpu, setModalGpu] = useState("L4");

  const [loading, setLoading] = useState(false);
  const [testingConnection, setTestingConnection] = useState(false);
  const [pushingWorker, setPushingWorker] = useState(false);

  const [connectionResult, setConnectionResult] = useState<{ success: boolean; message: string } | null>(null);
  const [pushResult, setPushResult] = useState<{ success: boolean; message: string; url?: string } | null>(null);
  const pendingSaveRef = useRef<Promise<void> | null>(null);

  const onStatusChangeRef = useRef(onStatusChange);
  useEffect(() => {
    onStatusChangeRef.current = onStatusChange;
  }, [onStatusChange]);

  const computeStatus = (res: SystemSettings): "unconfigured" | "connected" => {
    const kaggleOk = Boolean(res.kaggle_username && res.kaggle_key_configured);
    const modalOk = Boolean(res.modal_token_id && res.modal_token_secret_configured);
    const wm = res.worker_mode || "kaggle";
    if (wm === "mock") return "connected";
    if (wm === "modal") return modalOk ? "connected" : "unconfigured";
    if (wm === "auto") return modalOk || kaggleOk ? "connected" : "unconfigured";
    return kaggleOk ? "connected" : "unconfigured";
  };

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    (async () => {
      await Promise.resolve();
      if (!active) return;
      setLoading(true);
      setConnectionResult(null);
      setPushResult(null);
      try {
        const res = await api.getSettings();
        if (!active) return;
        setConfig(res);
        setUsername(res.kaggle_username || "");
        setModalTokenId(res.modal_token_id || "");
        setModalGpu(res.modal_gpu || "L4");
        const wm = res.worker_mode || "kaggle";
        setWorkerMode(wm);
        setProviderTab(wm === "kaggle" ? "kaggle" : "modal");
        onStatusChangeRef.current?.(computeStatus(res));
      } catch (err: unknown) {
        if (!active) return;
        setConnectionResult({
          success: false,
          message: getErrorMessage(err, "Không thể tải cấu hình GPU Worker."),
        });
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  const performSave = async (
    payload: SettingsUpdateRequest,
    opts?: { clearKaggleKey?: boolean; clearModalSecret?: boolean }
  ) => {
    const task = (async () => {
      await api.updateSettings(payload);
      const res = await api.getSettings();
      setConfig(res);
      setWorkerMode(res.worker_mode || "kaggle");
      if (opts?.clearKaggleKey) setKey("");
      if (opts?.clearModalSecret) setModalTokenSecret("");
      onStatusChangeRef.current?.(computeStatus(res));
    })();
    pendingSaveRef.current = task;
    try {
      await task;
    } finally {
      if (pendingSaveRef.current === task) {
        pendingSaveRef.current = null;
      }
    }
  };

  const handleWorkerModeChange = async (nextMode: string) => {
    setWorkerMode(nextMode);
    if (nextMode === "modal") setProviderTab("modal");
    else if (nextMode === "kaggle") setProviderTab("kaggle");
    try {
      await performSave({ worker_mode: nextMode });
      setConnectionResult({
        success: true,
        message: `Đã chuyển chế độ điều phối sang: ${
          nextMode === "modal"
            ? "Modal Serverless GPU (Siêu tốc)"
            : nextMode === "auto"
            ? "Tự động Hybrid (Kaggle + Modal dự phòng)"
            : nextMode === "kaggle"
            ? "Kaggle GPU Worker"
            : "Mock (Giả lập)"
        }.`,
      });
    } catch (err: unknown) {
      setConnectionResult({
        success: false,
        message: `Không thể đổi chế độ Worker: ${getErrorMessage(err)}`,
      });
    }
  };

  const handleAutoSaveKaggle = async (field: "username" | "key", val: string) => {
    const payload: SettingsUpdateRequest = {};
    if (field === "username") {
      if (val.trim() === (config?.kaggle_username || "")) return;
      payload.kaggle_username = val.trim();
    } else {
      if (!val.trim()) return;
      payload.kaggle_key = val.trim();
    }
    try {
      await performSave(payload, { clearKaggleKey: field === "key" });
    } catch (err: unknown) {
      setConnectionResult({
        success: false,
        message: `Lưu cấu hình Kaggle thất bại: ${getErrorMessage(err)}`,
      });
    }
  };

  const handleAutoSaveModal = async (field: "token_id" | "token_secret" | "gpu", val: string) => {
    const payload: SettingsUpdateRequest = {};
    if (field === "token_id") {
      if (val.trim() === (config?.modal_token_id || "")) return;
      payload.modal_token_id = val.trim();
    } else if (field === "token_secret") {
      if (!val.trim()) return;
      payload.modal_token_secret = val.trim();
    } else {
      if (val === (config?.modal_gpu || "L4")) return;
      payload.modal_gpu = val;
    }
    try {
      await performSave(payload, { clearModalSecret: field === "token_secret" });
    } catch (err: unknown) {
      setConnectionResult({
        success: false,
        message: `Lưu cấu hình Modal thất bại: ${getErrorMessage(err)}`,
      });
    }
  };

  const flushPendingChanges = async () => {
    if (pendingSaveRef.current) {
      await pendingSaveRef.current;
    }
    const payload: SettingsUpdateRequest = {};
    let hasChanges = false;
    if (username.trim() !== (config?.kaggle_username || "")) {
      payload.kaggle_username = username.trim();
      hasChanges = true;
    }
    if (key.trim()) {
      payload.kaggle_key = key.trim();
      hasChanges = true;
    }
    if (modalTokenId.trim() !== (config?.modal_token_id || "")) {
      payload.modal_token_id = modalTokenId.trim();
      hasChanges = true;
    }
    if (modalTokenSecret.trim()) {
      payload.modal_token_secret = modalTokenSecret.trim();
      hasChanges = true;
    }
    if (modalGpu !== (config?.modal_gpu || "L4")) {
      payload.modal_gpu = modalGpu;
      hasChanges = true;
    }
    if (hasChanges) {
      await performSave(payload, {
        clearKaggleKey: Boolean(payload.kaggle_key),
        clearModalSecret: Boolean(payload.modal_token_secret),
      });
    }
  };

  const handleTestKaggle = async () => {
    setTestingConnection(true);
    setConnectionResult(null);
    try {
      await flushPendingChanges();
      const res = await api.testKaggleConnection();
      setConnectionResult(res);
      onStatusChange?.(res.success ? "connected" : "error");
    } catch (err: unknown) {
      setConnectionResult({
        success: false,
        message: getErrorMessage(err, "Không thể kết nối đến máy chủ API hoặc lệnh kiểm tra thất bại."),
      });
      onStatusChange?.("error");
    } finally {
      setTestingConnection(false);
    }
  };

  const handlePushKaggle = async () => {
    setPushingWorker(true);
    setPushResult(null);
    setConnectionResult(null);
    try {
      await flushPendingChanges();
      const res = await api.pushNotebook();
      setPushResult(res);
      onStatusChange?.(res.success ? "connected" : "error");
    } catch (err: unknown) {
      setPushResult({
        success: false,
        message: getErrorMessage(err, "Lỗi hệ thống khi đẩy notebook lên Kaggle."),
      });
      onStatusChange?.("error");
    } finally {
      setPushingWorker(false);
    }
  };

  const handleTestModal = async () => {
    setTestingConnection(true);
    setConnectionResult(null);
    try {
      await flushPendingChanges();
      const res = await api.testModalConnection();
      setConnectionResult(res);
      onStatusChange?.(res.success ? "connected" : "error");
    } catch (err: unknown) {
      setConnectionResult({
        success: false,
        message: getErrorMessage(err, "Không thể kiểm tra kết nối Modal."),
      });
      onStatusChange?.("error");
    } finally {
      setTestingConnection(false);
    }
  };

  const handleDeployModal = async () => {
    setPushingWorker(true);
    setPushResult(null);
    setConnectionResult(null);
    try {
      await flushPendingChanges();
      const res = await api.deployModalWorker();
      setPushResult(res);
      onStatusChange?.(res.success ? "connected" : "error");
    } catch (err: unknown) {
      setPushResult({
        success: false,
        message: getErrorMessage(err, "Lỗi triển khai Worker lên Modal."),
      });
      onStatusChange?.("error");
    } finally {
      setPushingWorker(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="gpu-settings-modal-title"
      className="fixed inset-0 bg-black/55 backdrop-blur-sm flex items-center justify-center z-[70] p-4 lg:pl-fluid-sidebar animate-fadeIn"
      onClick={onClose}
    >
      <div
        className="bg-card border border-border rounded-[20px] p-6 max-w-xl w-full flex flex-col gap-4 shadow-2xl relative animate-fadeIn max-h-[92vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          aria-label="Đóng cài đặt GPU Worker"
          onClick={onClose}
          className="min-w-[40px] min-h-[40px] flex items-center justify-center absolute right-4 top-4 text-muted-foreground hover:text-foreground rounded-full hover:bg-muted cursor-pointer"
          title="Đóng"
        >
          <X className="w-4.5 h-4.5" />
        </button>

        <div className="flex items-center gap-3 border-b border-border pb-3">
          <div className="bg-primary/10 p-2 rounded-xl text-primary">
            <Settings className="w-5 h-5" />
          </div>
          <div>
            <h3 id="gpu-settings-modal-title" className="font-bold text-foreground text-sm">
              Cấu hình Hạ tầng GPU Worker (Modal &amp; Kaggle)
            </h3>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Liên kết Modal Serverless GPU (khởi động siêu tốc ~3s) hoặc Kaggle GPU miễn phí.
            </p>
          </div>
        </div>

        {/* Active Worker Engine Selector */}
        <div className="flex flex-col gap-1.5 bg-background/60 border border-border rounded-xl p-3">
          <label className="text-[11px] font-bold text-foreground flex items-center gap-1.5">
            <Zap className="w-3.5 h-3.5 text-primary" />
            <span>Chế độ Điều phối GPU đang sử dụng</span>
          </label>
          <select
            value={workerMode}
            onChange={(e) => handleWorkerModeChange(e.target.value)}
            disabled={loading}
            className="bg-card border border-border rounded-lg p-2.5 text-xs font-medium text-foreground focus:outline-none focus:border-primary cursor-pointer"
          >
            <option value="modal">⚡ Modal Serverless GPU (GPU Snapshot siêu tốc ~3-5s, không xếp hàng)</option>
            <option value="auto">🔄 Tự động Hybrid (Ưu tiên Kaggle rảnh, tự chuyển Modal sau 25s nếu kẹt queue)</option>
            <option value="kaggle">🆓 Kaggle GPU Worker (Miễn phí 30h/tuần)</option>
            <option value="mock">🧪 Giả lập (Mock Mode - Không dùng GPU)</option>
          </select>
        </div>

        {/* Provider Tab Switcher */}
        <div className="grid grid-cols-2 gap-2 bg-muted/50 p-1 rounded-xl border border-border/70">
          <button
            type="button"
            onClick={() => {
              setProviderTab("modal");
              setConnectionResult(null);
              setPushResult(null);
            }}
            className={`py-2 px-3 rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 transition-all cursor-pointer ${
              providerTab === "modal"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Zap className="w-3.5 h-3.5" />
            <span>Modal Serverless GPU</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setProviderTab("kaggle");
              setConnectionResult(null);
              setPushResult(null);
            }}
            className={`py-2 px-3 rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 transition-all cursor-pointer ${
              providerTab === "kaggle"
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Server className="w-3.5 h-3.5" />
            <span>Kaggle GPU</span>
          </button>
        </div>

        {providerTab === "modal" ? (
          <div className="flex flex-col gap-4">
            <div className="bg-primary/15 border border-primary/25 rounded-xl p-3 flex flex-col gap-2 shadow-inner">
              <div className="flex items-center gap-2 text-primary">
                <HelpCircle className="w-4 h-4 flex-shrink-0" />
                <h4 className="font-semibold text-xs text-foreground">
                  Cách lấy Token Modal (Tặng sẵn $30 miễn phí/tháng ~ 50.000+ câu TTS)
                </h4>
              </div>
              <div className="text-[10px] text-muted-foreground space-y-1">
                <p className="leading-relaxed">
                  1. Truy cập{" "}
                  <a
                    href="https://modal.com/settings/tokens"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:text-primary/90 font-bold underline inline-flex items-center gap-0.5"
                  >
                    Modal API Tokens
                  </a>{" "}
                  và bấm <strong>New Token</strong>.
                </p>
                <p className="leading-relaxed">
                  2. Dán <code className="text-primary/90 font-mono">Token ID (ak-...)</code> và{" "}
                  <code className="text-primary/90 font-mono">Token Secret (as-...)</code> vào 2 ô bên dưới.
                </p>
                <p className="leading-relaxed">
                  3. Bấm <strong>Triển khai Worker lên Modal</strong> (chỉ cần chạy 1 lần đầu tiên để tạo GPU Memory Snapshot).
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="flex flex-col gap-1.5">
                <label className="text-xs font-semibold text-muted-foreground">Modal Token ID</label>
                <input
                  type="text"
                  value={modalTokenId}
                  onChange={(e) => setModalTokenId(e.target.value)}
                  onBlur={() => handleAutoSaveModal("token_id", modalTokenId)}
                  placeholder="ak-..."
                  className="bg-background border border-border rounded-lg p-2.5 text-xs text-foreground font-mono focus:outline-none focus:border-primary transition-colors"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-semibold text-muted-foreground">Modal Token Secret</label>
                  {config?.modal_token_secret_configured && (
                    <span className="text-[10px] text-success font-bold flex items-center gap-0.5">
                      ✓ Đã thiết lập
                    </span>
                  )}
                </div>
                <input
                  type="password"
                  value={modalTokenSecret}
                  onChange={(e) => setModalTokenSecret(e.target.value)}
                  onBlur={() => handleAutoSaveModal("token_secret", modalTokenSecret)}
                  placeholder={
                    config?.modal_token_secret_configured
                      ? "•••••••••••••••• (Nhập mới tự lưu)"
                      : "as-..."
                  }
                  className="bg-background border border-border rounded-lg p-2.5 text-xs text-foreground font-mono focus:outline-none focus:border-primary transition-colors"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-xs font-semibold text-muted-foreground">Cấu hình GPU trên Modal</label>
              <select
                value={modalGpu}
                onChange={(e) => {
                  setModalGpu(e.target.value);
                  handleAutoSaveModal("gpu", e.target.value);
                }}
                className="bg-background border border-border rounded-lg p-2.5 text-xs text-foreground focus:outline-none focus:border-primary cursor-pointer"
              >
                <option value="L4">NVIDIA L4 24GB (Khuyên dùng — Nhanh gấp đôi &amp; rẻ hơn trên mỗi câu TTS)</option>
                <option value="T4">NVIDIA Tesla T4 16GB (Tiết kiệm cơ bản)</option>
                <option value="A10G">NVIDIA A10G 24GB (Hiệu năng cao cho Dubbing dài)</option>
              </select>
            </div>

            {connectionResult && (
              <div
                className={`p-3 rounded-lg text-xs border flex items-start gap-1.5 ${
                  connectionResult.success
                    ? "bg-success/10 border-success/20 text-success"
                    : "bg-destructive/10 border-destructive/20 text-destructive"
                }`}
              >
                <span className="font-bold">{connectionResult.success ? "✓" : "✗"}</span>
                <span className="break-words">{connectionResult.message}</span>
              </div>
            )}

            {pushResult && (
              <div
                className={`p-4 rounded-xl text-xs border flex flex-col gap-2.5 ${
                  pushResult.success
                    ? "bg-primary/10 border-primary/20 text-primary/90"
                    : "bg-destructive/10 border-destructive/20 text-destructive"
                }`}
              >
                <div className="flex items-start gap-1.5">
                  <span className="font-bold">{pushResult.success ? "✓" : "✗"}</span>
                  <span className="break-words font-medium">{pushResult.message}</span>
                </div>
                {pushResult.success && pushResult.url && (
                  <a
                    href={pushResult.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline font-bold inline-flex items-center gap-1 self-start text-[11px]"
                  >
                    <ExternalLink className="w-3 h-3" />
                    <span>Xem App trên Modal Dashboard</span>
                  </a>
                )}
              </div>
            )}

            <div className="flex items-center justify-between gap-3 mt-1 border-t border-border pt-3.5">
              <button
                type="button"
                onClick={handleTestModal}
                disabled={testingConnection || loading || pushingWorker}
                className="min-h-[44px] flex-grow flex items-center justify-center gap-1.5 bg-muted hover:bg-muted/80 text-foreground font-bold text-xs px-4 py-2.5 rounded-lg transition-colors cursor-pointer border border-border/80 disabled:opacity-55 disabled:cursor-not-allowed"
              >
                {testingConnection ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang kiểm tra...</span>
                  </>
                ) : (
                  <span>Kiểm tra kết nối Modal</span>
                )}
              </button>

              <button
                type="button"
                onClick={handleDeployModal}
                disabled={pushingWorker || loading || testingConnection}
                className="min-h-[44px] flex-grow flex items-center justify-center gap-1.5 bg-primary/20 hover:bg-primary/30 text-primary font-bold text-xs px-4 py-2.5 rounded-lg transition-colors cursor-pointer border border-primary/20 disabled:opacity-55 disabled:cursor-not-allowed"
              >
                {pushingWorker ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang triển khai (~1-2p)...</span>
                  </>
                ) : (
                  <span>Triển khai Worker lên Modal</span>
                )}
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <div className="bg-primary/15 border border-primary/25 rounded-xl p-3 flex flex-col gap-2.5 shadow-inner">
              <div className="flex items-center gap-2 text-primary">
                <HelpCircle className="w-4 h-4 flex-shrink-0" />
                <h4 className="font-semibold text-xs text-foreground">Cách lấy cấu hình kết nối Kaggle</h4>
              </div>
              <div className="text-[10px] text-muted-foreground space-y-1.5">
                <p className="leading-relaxed">
                  1. Truy cập{" "}
                  <a
                    href="https://www.kaggle.com/settings"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:text-primary/90 font-bold underline inline-flex items-center gap-0.5"
                  >
                    Kaggle Settings
                  </a>{" "}
                  và bấm <strong>Create New Token</strong> trong mục API để tải về file{" "}
                  <code className="text-warning font-mono">kaggle.json</code>.
                </p>
                <p className="leading-relaxed">
                  2. Sao chép giá trị <code className="text-primary/90 font-mono">username</code> và{" "}
                  <code className="text-primary/90 font-mono">key</code> vào 2 ô bên dưới.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="flex flex-col gap-1.5">
                <label className="text-xs font-semibold text-muted-foreground">Kaggle Username</label>
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  onBlur={() => handleAutoSaveKaggle("username", username)}
                  placeholder="Nhập username..."
                  className="bg-background border border-border rounded-lg p-2.5 text-xs text-foreground focus:outline-none focus:border-primary transition-colors"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-semibold text-muted-foreground">Kaggle API Key</label>
                  {config?.kaggle_key_configured && (
                    <span className="text-[10px] text-success font-bold flex items-center gap-0.5">
                      ✓ Đã thiết lập
                    </span>
                  )}
                </div>
                <input
                  type="password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  onBlur={() => handleAutoSaveKaggle("key", key)}
                  placeholder={
                    config?.kaggle_key_configured
                      ? "•••••••••••••••• (Nhập mới tự lưu)"
                      : "Nhập API Key..."
                  }
                  className="bg-background border border-border rounded-lg p-2.5 text-xs text-foreground focus:outline-none focus:border-primary transition-colors"
                />
              </div>
            </div>

            {connectionResult && (
              <div
                className={`p-3 rounded-lg text-xs border flex items-start gap-1.5 ${
                  connectionResult.success
                    ? "bg-success/10 border-success/20 text-success"
                    : "bg-destructive/10 border-destructive/20 text-destructive"
                }`}
              >
                <span className="font-bold">{connectionResult.success ? "✓" : "✗"}</span>
                <span className="break-words">{connectionResult.message}</span>
              </div>
            )}

            {pushResult && (
              <div
                className={`p-4 rounded-xl text-xs border flex flex-col gap-2.5 ${
                  pushResult.success
                    ? "bg-primary/10 border-primary/20 text-primary/90"
                    : "bg-destructive/10 border-destructive/20 text-destructive"
                }`}
              >
                <div className="flex items-start gap-1.5">
                  <span className="font-bold">{pushResult.success ? "✓" : "✗"}</span>
                  <span className="break-words font-medium">{pushResult.message}</span>
                </div>
                {pushResult.success && pushResult.url && (
                  <a
                    href={pushResult.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary hover:underline font-bold inline-flex items-center gap-1 self-start text-[11px]"
                  >
                    <ExternalLink className="w-3 h-3" />
                    <span>Mở Notebook trên Kaggle</span>
                  </a>
                )}
              </div>
            )}

            <div className="flex items-center justify-between gap-3 mt-1 border-t border-border pt-3.5">
              <button
                type="button"
                onClick={handleTestKaggle}
                disabled={testingConnection || loading || pushingWorker}
                className="min-h-[44px] flex-grow flex items-center justify-center gap-1.5 bg-muted hover:bg-muted/80 text-foreground font-bold text-xs px-4 py-2.5 rounded-lg transition-colors cursor-pointer border border-border/80 disabled:opacity-55 disabled:cursor-not-allowed"
              >
                {testingConnection ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang kết nối...</span>
                  </>
                ) : (
                  <span>Kiểm tra kết nối Kaggle</span>
                )}
              </button>

              <button
                type="button"
                onClick={handlePushKaggle}
                disabled={pushingWorker || loading || testingConnection}
                className="min-h-[44px] flex-grow flex items-center justify-center gap-1.5 bg-primary/20 hover:bg-primary/30 text-primary font-bold text-xs px-4 py-2.5 rounded-lg transition-colors cursor-pointer border border-primary/20 disabled:opacity-55 disabled:cursor-not-allowed"
              >
                {pushingWorker ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Đang đẩy notebook...</span>
                  </>
                ) : (
                  <span>Đẩy Notebook lên Kaggle</span>
                )}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

const Loader2 = ({ className }: { className?: string }) => (
  <svg
    className={`animate-spin ${className}`}
    xmlns="http://www.w3.org/2000/svg"
    fill="none"
    viewBox="0 0 24 24"
  >
    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
    <path
      className="opacity-75"
      fill="currentColor"
      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
    ></path>
  </svg>
);
