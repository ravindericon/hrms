const TOKEN_KEY = "hrms_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function errMessage(body, status) {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return `Request failed (${status})`;
}

async function request(method, path, { body, params, form, raw } = {}) {
  const url = new URL(path, window.location.origin);
  Object.entries(params || {}).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && url.searchParams.set(k, v));
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(url, { method, headers, body: payload });
  if (res.status === 401 && token && !path.includes("/auth/login")) {
    setToken(null);
    window.location.assign("/login");
    throw new ApiError(401, "Session expired");
  }
  if (!res.ok) {
    let b = null;
    try {
      b = await res.json();
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, errMessage(b, res.status));
  }
  if (raw) return res;
  return res.status === 204 ? null : res.json();
}

export const api = {
  get: (p, params) => request("GET", p, { params }),
  post: (p, body, params) => request("POST", p, { body, params }),
  put: (p, body) => request("PUT", p, { body }),
  patch: (p, body) => request("PATCH", p, { body }),
  del: (p, body) => request("DELETE", p, { body }),
  upload: (p, file) => {
    const form = new FormData();
    form.append("file", file);
    return request("POST", p, { form });
  },
  async download(path, params, filename) {
    const res = await request("GET", path, { params, raw: true });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    URL.revokeObjectURL(a.href);
  },
};
