import axios, {
  AxiosError,
  AxiosInstance,
  InternalAxiosRequestConfig,
} from "axios";

export const API_BASE_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000";

/* localStorage keys — exact legacy contract. */
const ACCESS_TOKEN_KEY = "jf_access_token";
const REFRESH_TOKEN_KEY = "jf_refresh_token";
const TOKEN_TIMESTAMP_KEY = "jf_token_timestamp";
const LEGACY_TOKEN_KEYS = {
  access: ["access_token", "accessToken"],
  refresh: ["refresh_token", "refreshToken"],
  timestamp: ["token_timestamp", "tokenTimestamp"],
} as const;

const REFRESH_TIMEOUT_MS = 15000;
const TOKEN_EXPIRY_LEEWAY_SECONDS = 30;

function tokenIsExpired(token: string, leewaySeconds = 0): boolean {
  try {
    const encodedPayload = token.split(".")[1];
    if (!encodedPayload) {
      return true;
    }
    const normalized = encodedPayload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
    const payload = JSON.parse(atob(padded)) as { exp?: unknown };
    return (
      typeof payload.exp !== "number" ||
      payload.exp * 1000 <= Date.now() + leewaySeconds * 1000
    );
  } catch {
    return true;
  }
}

export interface TokenResponse {
  access: string;
  refresh: string;
}

interface RefreshTokenResponse {
  access: string;
  refresh?: string;
}

export interface LoginCredentials {
  username: string;
  password: string;
}

interface ExtendedAxiosRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

export type QueryParams = Record<string, unknown> & {
  /** Escape hatch: skip the automatic hidden=<bool> injection on GET. */
  _skipHiddenParam?: boolean;
};

export class ResourceNotFound extends Error {}

class ApiClient {
  private client: AxiosInstance;
  private accessToken: string | null = null;
  private refreshToken: string | null = null;
  private refreshPromise: Promise<string | null> | null = null;

  constructor() {
    this.client = axios.create({
      baseURL: API_BASE_URL,
      headers: { "Content-Type": "application/json" },
      timeout: 30000,
    });

    this.loadTokens();

    /* Request: preemptive refresh when only a refresh token exists,
     * then attach Authorization. */
    this.client.interceptors.request.use(
      async (config: InternalAxiosRequestConfig) => {
        if (
          config.url?.includes("/auth/login/") ||
          config.url?.includes("/auth/refresh/")
        ) {
          return config;
        }

        if (!this.accessToken && this.refreshToken) {
          const refreshedToken = await this.refreshAccessToken();
          if (!refreshedToken) {
            this.redirectToLogin();
            return Promise.reject(new Error("Authentication refresh failed."));
          }
        }

        if (this.accessToken && config.headers) {
          config.headers.Authorization = `Bearer ${this.accessToken}`;
        }
        return config;
      },
      (error) => Promise.reject(error),
    );

    /* Response: on 401, refresh once. Concurrent requests share one promise. */
    this.client.interceptors.response.use(
      (response) => response,
      async (error: AxiosError) => {
        const originalRequest = error.config as ExtendedAxiosRequestConfig;
        const requestUrl = originalRequest?.url || "";
        const isLoginRequest = requestUrl.includes("/auth/login/");
        const isRefreshRequest = requestUrl.includes("/auth/refresh/");

        if (error.response?.status !== 401 || !originalRequest) {
          return Promise.reject(error);
        }

        /* Auth endpoints must never recursively enter token refresh. */
        if (isLoginRequest) {
          return Promise.reject(error);
        }
        if (isRefreshRequest || originalRequest._retry || !this.refreshToken) {
          this.logout();
          this.redirectToLogin();
          return Promise.reject(error);
        }

        originalRequest._retry = true;
        const newAccessToken = await this.refreshAccessToken();
        if (newAccessToken && originalRequest.headers) {
          originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
          return this.client(originalRequest);
        }

        this.logout();
        this.redirectToLogin();
        return Promise.reject(error);
      },
    );
  }

  private redirectToLogin(): void {
    if (
      typeof window !== "undefined" &&
      window.location.pathname !== "/login"
    ) {
      window.location.href = "/login";
    }
  }

  private loadTokens(): void {
    this.migrateLegacyTokens();

    const storedRefresh = localStorage.getItem(REFRESH_TOKEN_KEY);
    if (storedRefresh && tokenIsExpired(storedRefresh)) {
      this.clearTokens();
      return;
    }
    this.refreshToken = storedRefresh;

    const storedAccess = localStorage.getItem(ACCESS_TOKEN_KEY);
    if (
      storedAccess &&
      !tokenIsExpired(storedAccess, TOKEN_EXPIRY_LEEWAY_SECONDS)
    ) {
      this.accessToken = storedAccess;
    } else {
      localStorage.removeItem(ACCESS_TOKEN_KEY);
      this.accessToken = null;
    }
  }

  private migrateLegacyTokens(): void {
    const migrate = (target: string, aliases: readonly string[]) => {
      if (!localStorage.getItem(target)) {
        const legacyValue = aliases
          .map((key) => localStorage.getItem(key))
          .find((value): value is string => !!value);
        if (legacyValue) {
          localStorage.setItem(target, legacyValue);
        }
      }
      aliases.forEach((key) => localStorage.removeItem(key));
    };

    migrate(ACCESS_TOKEN_KEY, LEGACY_TOKEN_KEYS.access);
    migrate(REFRESH_TOKEN_KEY, LEGACY_TOKEN_KEYS.refresh);
    migrate(TOKEN_TIMESTAMP_KEY, LEGACY_TOKEN_KEYS.timestamp);
  }

  private saveTokens(access: string, refresh: string): void {
    this.accessToken = access;
    this.refreshToken = refresh;
    localStorage.setItem(ACCESS_TOKEN_KEY, access);
    localStorage.setItem(REFRESH_TOKEN_KEY, refresh);
    localStorage.setItem(TOKEN_TIMESTAMP_KEY, Date.now().toString());
  }

  private clearTokens(): void {
    this.accessToken = null;
    this.refreshToken = null;
    localStorage.removeItem(ACCESS_TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
    localStorage.removeItem(TOKEN_TIMESTAMP_KEY);
    Object.values(LEGACY_TOKEN_KEYS).forEach((keys) => {
      keys.forEach((key) => localStorage.removeItem(key));
    });
    localStorage.removeItem("is_superuser");
    localStorage.setItem("hidden", "false");
  }

  async login(credentials: LoginCredentials): Promise<TokenResponse> {
    try {
      const response = await this.client.post<TokenResponse>(
        "/auth/login/",
        credentials,
      );
      const { access, refresh } = response.data;
      this.saveTokens(access, refresh);
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async refreshAccessToken(): Promise<string | null> {
    if (!this.refreshToken) {
      return null;
    }
    if (this.refreshPromise) {
      return this.refreshPromise;
    }

    const refreshToken = this.refreshToken;
    this.refreshPromise = axios
      .post<RefreshTokenResponse>(
        `${API_BASE_URL}/auth/refresh/`,
        { refresh: refreshToken },
        {
          headers: { "Content-Type": "application/json" },
          timeout: REFRESH_TIMEOUT_MS,
        },
      )
      .then(({ data }) => {
        this.accessToken = data.access;
        localStorage.setItem(ACCESS_TOKEN_KEY, data.access);
        localStorage.setItem(TOKEN_TIMESTAMP_KEY, Date.now().toString());

        /* SimpleJWT may rotate and blacklist the submitted refresh token. */
        if (data.refresh) {
          this.refreshToken = data.refresh;
          localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh);
        }
        return data.access;
      })
      .catch(() => {
        if (this.refreshToken === refreshToken) {
          this.clearTokens();
        }
        return null;
      })
      .finally(() => {
        this.refreshPromise = null;
      });

    return this.refreshPromise;
  }

  logout(): void {
    this.clearTokens();
  }

  isAuthenticated(): boolean {
    return !!this.accessToken || !!this.refreshToken;
  }

  getAccessToken(): string | null {
    return this.accessToken;
  }

  getRefreshToken(): string | null {
    return this.refreshToken;
  }

  /**
   * hidden=true only when the current user is a superuser AND hidden mode
   * is active. Keys are exactly `is_superuser` and `hidden` — the legacy
   * `hiddenMode` key is dead and must never be read.
   */
  private getHiddenParam(): string {
    try {
      if (localStorage.getItem("is_superuser") !== "true") {
        return "false";
      }
      return localStorage.getItem("hidden") === "true" ? "true" : "false";
    } catch {
      return "false";
    }
  }

  private addHiddenParam(params?: QueryParams): Record<string, unknown> {
    const hiddenValue = this.getHiddenParam();

    if (!params) {
      return { hidden: hiddenValue };
    }

    if (params._skipHiddenParam) {
      const { _skipHiddenParam: _omitted, ...rest } = params;
      return rest;
    }

    if (params.hidden !== undefined) {
      return params;
    }

    return { ...params, hidden: hiddenValue };
  }

  /** GET — automatically carries hidden=<bool>. */
  async get<T>(url: string, params?: QueryParams): Promise<T> {
    try {
      const response = await this.client.get<T>(url, {
        params: this.addHiddenParam(params),
      });
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async post<T>(url: string, data?: unknown): Promise<T> {
    try {
      const response = await this.client.post<T>(url, data);
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async put<T>(url: string, data?: unknown): Promise<T> {
    try {
      const response = await this.client.put<T>(url, data);
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async patch<T>(url: string, data?: unknown): Promise<T> {
    try {
      const response = await this.client.patch<T>(url, data);
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  async delete<T>(url: string): Promise<T> {
    try {
      const response = await this.client.delete<T>(url);
      return response.data;
    } catch (error) {
      throw this.handleError(error);
    }
  }

  private handleError(error: unknown): Error {
    if (axios.isAxiosError(error)) {
      if (!error.response) {
        return new Error("Network error. Please check your connection.");
      }

      const status = error.response.status;
      const data = error.response.data as
        | { detail?: string; message?: string; error?: string }
        | undefined;

      if (status === 401) {
        return new Error("Authentication failed. Please login again.");
      }
      if (status === 403) {
        return new Error(
          "Permission denied. You do not have access to this resource.",
        );
      }
      if (status === 404) {
        return new ResourceNotFound("Resource not found.");
      }
      if (status >= 500) {
        return new Error("Server error. Please try again later.");
      }

      const message =
        data?.detail ||
        data?.message ||
        data?.error ||
        error.message ||
        "An error occurred";
      return new Error(message);
    }

    if (error instanceof Error) {
      return error;
    }
    return new Error("An unknown error occurred");
  }

  /** POST /movies/progress/ — used for both movies and episodes. */
  async saveProgress(data: {
    hash: string;
    time: number;
    volume?: number;
    speed?: number;
  }): Promise<{ status: string; message: string }> {
    return this.post("/movies/progress/", data);
  }
}

export const apiClient = new ApiClient();
