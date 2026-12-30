import { Link } from "@tanstack/react-router";
import { TELEGRAM_URL } from "@/lib/site";
import { SocialLinks } from "./SocialLinks";

export function Footer() {
  return (
    <footer id="site-footer" className="border-t border-surface-700 bg-surface-800">
      <div className="max-w-7xl mx-auto px-6 pt-10 pb-12 grid grid-cols-2 md:grid-cols-4 gap-8 text-sm">
        <div className="col-span-2 md:col-span-1">
          <div className="font-bold text-lg tracking-tighter">
            BuenChollo<span className="text-cyan-glow"> Tech</span>
          </div>
          <p className="mt-2 text-xs text-muted-foreground leading-relaxed">
            Chollos y ofertas de tecnología en España, verificados a diario.
          </p>
          <SocialLinks className="mt-4" />
        </div>
        <div>
          <h4 className="font-mono text-xs uppercase text-cyan-glow mb-3">Navegar</h4>
          <ul className="space-y-2 text-muted-foreground">
            <li>
              <Link to="/" className="hover:text-foreground">
                Inicio
              </Link>
            </li>
            <li>
              <Link to="/explorar" className="hover:text-foreground">
                Explorar
              </Link>
            </li>
            <li>
              <Link to="/categorias" className="hover:text-foreground">
                Categorías
              </Link>
            </li>
            <li>
              <Link to="/blog" className="hover:text-foreground">
                Blog y guías de compra
              </Link>
            </li>
            <li>
              <a href={TELEGRAM_URL} className="hover:text-foreground" rel="noopener">
                Canal de Telegram
              </a>
            </li>
          </ul>
        </div>
        <div>
          <h4 className="font-mono text-xs uppercase text-cyan-glow mb-3">Cuenta</h4>
          <ul className="space-y-2 text-muted-foreground">
            <li>
              <Link to="/login" className="hover:text-foreground">
                Acceder
              </Link>
            </li>
            <li>
              <Link to="/registro" className="hover:text-foreground">
                Crear cuenta
              </Link>
            </li>
            <li>
              <Link to="/alertas" className="hover:text-foreground">
                Mis alertas
              </Link>
            </li>
          </ul>
        </div>
        <div>
          <h4 className="font-mono text-xs uppercase text-cyan-glow mb-3">Info</h4>
          <ul className="space-y-2 text-muted-foreground">
            <li>
              <Link to="/sobre-nosotros" className="hover:text-foreground">
                Sobre nosotros
              </Link>
            </li>
            <li>
              <Link to="/preguntas-frecuentes" className="hover:text-foreground">
                Preguntas frecuentes
              </Link>
            </li>
            <li>
              <Link to="/contacto" className="hover:text-foreground">
                Contacto
              </Link>
            </li>
            <li>
              <Link to="/politica-de-privacidad" className="hover:text-foreground">
                Política de privacidad
              </Link>
            </li>
            <li>
              <Link to="/terminos-y-condiciones" className="hover:text-foreground">
                Términos y condiciones
              </Link>
            </li>
            <li>
              <Link to="/politica-de-cookies" className="hover:text-foreground">
                Política de cookies
              </Link>
            </li>
          </ul>
        </div>
        <div className="col-span-2 md:col-span-4 pt-4 border-t border-surface-700">
          <h4 className="font-mono text-xs uppercase text-cyan-glow mb-3">Aviso</h4>
          <p className="text-muted-foreground text-xs leading-relaxed max-w-3xl">
            BuenChollo Tech contiene enlaces de afiliado. Si compras a través de ellos, recibimos
            una pequeña comisión sin coste para ti.
          </p>
        </div>
      </div>
      {/* En Nochevieja, el año del servidor y el del navegador pueden no coincidir. */}
      <div
        suppressHydrationWarning
        className="border-t border-surface-700 px-6 py-4 text-center text-xs font-mono text-muted-foreground"
      >
        © {new Date().getFullYear()} BuenChollo Tech · v1.0
      </div>
    </footer>
  );
}
