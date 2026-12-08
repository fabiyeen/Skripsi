import type { NextConfig } from "next";

// The app fetches all data in the browser from the FastAPI backend,
// so the default (non-cacheComponents) rendering is enough.
const nextConfig: NextConfig = {};

export default nextConfig;
