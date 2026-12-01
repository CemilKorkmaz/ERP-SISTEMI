/** Görüntüleme biçimleyicileri (tr-TR). */

const timeFormatter = new Intl.DateTimeFormat("tr-TR", {
  hour: "2-digit",
  minute: "2-digit",
});

const timeWithSeconds = new Intl.DateTimeFormat("tr-TR", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const dateTimeFormatter = new Intl.DateTimeFormat("tr-TR", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

const dateFormatter = new Intl.DateTimeFormat("tr-TR", {
  day: "2-digit",
  month: "short",
  year: "numeric",
});

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("tr-TR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return timeFormatter.format(date);
}

export function formatTimeSeconds(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return timeWithSeconds.format(date);
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return dateTimeFormatter.format(date);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return dateFormatter.format(date);
}

export function formatAge(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "veri yok";
  if (seconds < 5) return "şimdi";
  if (seconds < 60) return `${Math.round(seconds)} sn önce`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} dk önce`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} sa önce`;
  return `${Math.floor(seconds / 86400)} gün önce`;
}

const STATUS_LABELS: Record<string, string> = {
  heating: "Isınıyor",
  holding: "Hedefte bekliyor",
  melting: "Ergitmede",
  soaking: "Homojenleşiyor",
  tapping: "Tahliye",
  idle: "Beklemede",
  stopped: "Durdu",
  fault: "Arıza",
  maintenance: "Bakımda",
  unknown: "Bilinmiyor",
};

export function statusLabel(status: string | null | undefined): string {
  if (!status) return "Bilinmiyor";
  return STATUS_LABELS[status] ?? status;
}

const KIND_LABELS: Record<string, string> = {
  melting: "Ergitme",
  homogenizing: "Homojenleştirme",
  tempering: "Temperleme",
  other: "Diğer",
};

export function kindLabel(kind: string | null | undefined): string {
  if (!kind) return "Diğer";
  return KIND_LABELS[kind] ?? kind;
}

const ROLE_LABELS: Record<string, string> = {
  admin: "Yönetici",
  manager: "Müdür",
  operator: "Operatör",
};

export function roleLabel(role: string | null | undefined): string {
  if (!role) return "—";
  return ROLE_LABELS[role] ?? role;
}

const SEVERITY_LABELS: Record<string, string> = {
  critical: "Kritik",
  warning: "Uyarı",
  info: "Bilgi",
};

export function severityLabel(severity: string): string {
  return SEVERITY_LABELS[severity] ?? severity;
}

export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  const total = Math.max(0, Math.round(minutes));
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  if (hours === 0) return `${rest} dk`;
  return `${hours} sa ${rest} dk`;
}
