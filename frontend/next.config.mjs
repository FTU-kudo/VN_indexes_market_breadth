/** @type {import('next').NextConfig} */
export default {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/localdata/:path*", destination: "http://127.0.0.1:8099/:path*" }];
  },
};
