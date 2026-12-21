import { useSiteConfig } from "../lib/config";

/**
 * Brand lockup: custom logo image when the site config provides one,
 * otherwise the Lume monogram and wordmark.
 */
export function BrandLogo({
  size = 28,
  className = "",
}: {
  size?: number;
  className?: string;
}) {
  const { config } = useSiteConfig();

  if (config.brand.logo_url) {
    return (
      <img
        src={config.brand.logo_url}
        alt={config.brand.name}
        style={{ height: size }}
        className={className}
      />
    );
  }

  return (
    <span className={`jf-brand ${className}`} style={{ fontSize: size * 0.94 }}>
      <svg
        width={size * 1.18}
        height={size * 1.18}
        viewBox="0 0 40 40"
        fill="var(--color-primary)"
        aria-hidden="true"
      >
        <g transform="translate(2.5 2)">
          <path d="M18 1H29L22.6 22.8C20.4 30 14.8 34 7.9 34H0L3.1 24H8.2C10.7 24 12.2 22.6 13 20.1Z" />
          <path d="m31.4 1 3.6 0-6.7 23c-2.2 7.6-7.3 11-15.5 11 6.2-2.2 10.2-6.4 12-12.5Z" />
          <path d="M7 1h8.5L12 13 4 8.7Z" />
        </g>
      </svg>
      {config.brand.name === "JohnFLIX" ? (
        <span>
          <b>John</b>FLIX
        </span>
      ) : (
        config.brand.name
      )}
    </span>
  );
}
