// The 10 MB explainer stays out of the web image. In a deployment Caddy
// serves it same-origin from the media folder synced out of the private
// model bucket (infra/aws/Caddyfile, /model-media/*); a build may point
// elsewhere with NEXT_PUBLIC_EXPLAINER_VIDEO_URL. Where nothing serves it,
// the poster stays and the page is unaffected (explainer-video.spec.ts).
export const EXPLAINER_VIDEO_URL =
  process.env.NEXT_PUBLIC_EXPLAINER_VIDEO_URL ||
  "/model-media/chart-explainer-16x9.mp4";
export const EXPLAINER_POSTER = "/media/chart-explainer-poster.jpg";
