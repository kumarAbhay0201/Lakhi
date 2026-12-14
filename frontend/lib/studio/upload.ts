/** Browser-to-storage upload with real progress. Video bytes never touch our servers. */

export type Progress = (loaded: number, total: number) => void;

export class UploadError extends Error {
  constructor(message: string, public retryable: boolean) {
    super(message);
  }
}

function putOnce(url: string, file: File, headers: Record<string, string>, onProgress: Progress, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded, e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(file.size, file.size);
        resolve();
      } else {
        // 4xx other than timeouts will not improve by retrying (expired or rejected link).
        reject(new UploadError(`Storage refused the upload (${xhr.status}).`, xhr.status >= 500 || xhr.status === 408));
      }
    };
    xhr.onerror = () => reject(new UploadError("Network problem during upload.", true));
    xhr.ontimeout = () => reject(new UploadError("The upload timed out.", true));
    xhr.onabort = () => reject(new UploadError("Upload cancelled.", false));
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(file);
  });
}

export async function uploadFile(
  url: string,
  file: File,
  headers: Record<string, string>,
  onProgress: Progress,
  signal?: AbortSignal,
  attempts = 3,
): Promise<void> {
  let last: unknown;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      onProgress(0, file.size);
      return await putOnce(url, file, headers, onProgress, signal);
    } catch (error) {
      last = error;
      if (!(error instanceof UploadError) || !error.retryable || signal?.aborted) break;
      await new Promise((r) => setTimeout(r, 1000 * attempt));
    }
  }
  throw last;
}

/** Length of a video file in seconds, or null if the browser cannot read it in time. */
export function readDuration(file: File, timeoutMs = 8000): Promise<number | null> {
  return new Promise((resolve) => {
    const video = document.createElement("video");
    const url = URL.createObjectURL(file);
    let settled = false;
    const finish = (value: number | null) => {
      if (settled) return;
      settled = true;
      URL.revokeObjectURL(url);
      video.removeAttribute("src");
      video.load();
      resolve(value);
    };
    const timer = window.setTimeout(() => finish(null), timeoutMs);
    video.preload = "metadata";
    video.onloadedmetadata = () => {
      window.clearTimeout(timer);
      finish(Number.isFinite(video.duration) && video.duration > 0 ? video.duration : null);
    };
    video.onerror = () => {
      window.clearTimeout(timer);
      finish(null);
    };
    video.src = url;
  });
}
