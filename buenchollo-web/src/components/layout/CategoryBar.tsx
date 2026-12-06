import { Link } from "@tanstack/react-router";
import { Compass, House, LayoutGrid, Newspaper } from "lucide-react";
import { SocialLinks } from "./SocialLinks";
import { NewDealsBadge } from "@/features/deals/components/NewDealsBadge";

const LINKS = [
  { label: "Inicio", to: "/" as const, icon: House },
  { label: "Chollos", to: "/explorar" as const, icon: Compass },
  { label: "Categorías", to: "/categorias" as const, icon: LayoutGrid },
  { label: "Blog", to: "/blog" as const, icon: Newspaper },
];

export function CategoryBar() {
  return (
    <nav
      aria-label="Navegación de chollos"
      className="site-nav bg-surface-800 border-b border-surface-700 overflow-x-auto"
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-6 flex items-center justify-between gap-2 sm:gap-6 whitespace-nowrap">
        <div className="flex items-center gap-1 sm:gap-2">
          {LINKS.map(({ label, to, icon: Icon }) => (
            <Link
              key={to}
              to={to}
              className="site-nav-link flex items-center gap-1.5 text-xs sm:text-sm font-semibold text-muted-foreground hover:text-cyan-glow py-3 transition-colors"
              activeProps={{ className: "text-cyan-glow" }}
            >
              {Icon && <Icon className="size-4" aria-hidden="true" />}
              {label}
              {to === "/" && <NewDealsBadge />}
            </Link>
          ))}
        </div>
        <SocialLinks className="shrink-0 my-1.5" />
      </div>
    </nav>
  );
}
