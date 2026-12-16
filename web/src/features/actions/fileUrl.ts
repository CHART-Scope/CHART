/**
 * The feed's pictures and PDFs live in a private bucket, so the browser never
 * loads a feed URL directly: the API serves each file by name from beside the
 * feed (`GET /actions/files/{images|documents}/{name}`, docs/actions.md).
 */
export function fileUrl(feedUrl: string): string {
  const parts = feedUrl.split("/");
  const name = parts.pop() ?? "";
  const folder = parts.pop() === "documents" ? "documents" : "images";
  return `/api/chart/actions/files/${folder}/${encodeURIComponent(name)}`;
}
