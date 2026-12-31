/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Evita que `next dev` reescriba el AGENTS.md del proyecto.
  agentRules: false,
  experimental: { agentUpgrade: false },
}

module.exports = nextConfig
