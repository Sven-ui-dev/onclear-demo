/** @type {import('next').NextConfig} */
const nextConfig = {
  // In der Entwicklung läuft die API mit uvicorn auf Port 8000, auf Vercel als Python-Funktion api/index.py
  rewrites: async () => [
    {
      source: "/api/py/:path*",
      destination:
        process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000/api/py/:path*" : "/api/",
    },
  ],
};
export default nextConfig;
