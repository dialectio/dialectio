import { routing } from "@/i18n/routing";
import { SITE_URL } from "@/lib/api";

export const dynamic = "force-static";

/** The index of the sitemaps (app/sitemaps/sitemap.ts), at the address search engines know. */
export function GET() {
  const files = routing.locales.map(
    (locale) => `<sitemap><loc>${SITE_URL}/sitemaps/sitemap/${locale}.xml</loc></sitemap>`,
  );
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${files.join("\n")}
</sitemapindex>
`,
    { headers: { "Content-Type": "application/xml" } },
  );
}
