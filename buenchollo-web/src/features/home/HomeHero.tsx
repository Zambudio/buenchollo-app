import { Link } from "@tanstack/react-router";
import { ArrowRight, BadgeCheck } from "lucide-react";

export function HomeHero() {
  return (
    <section className="home-hero" aria-labelledby="home-hero-heading">
      <img
        className="home-hero-art"
        src="/images/home-hero-neon.jpg"
        alt=""
        width="1914"
        height="822"
        decoding="async"
        fetchPriority="high"
      />
      <div className="home-hero-shade" aria-hidden="true" />
      <div className="home-hero-copy">
        <span className="home-hero-kicker">Selección BuenCholloTech</span>
        <h2 id="home-hero-heading">
          La tecnología que quieres,
          <span> a precio de chollo.</span>
        </h2>
        <p>
          Ofertas verificadas, precios revisados y cero morralla. Solo tecnología que merece la
          pena.
        </p>
        <div className="home-hero-actions">
          <Link to="/explorar" className="home-hero-cta">
            Ver los chollos <ArrowRight size={18} aria-hidden="true" />
          </Link>
          <span className="home-hero-proof">
            <BadgeCheck size={17} aria-hidden="true" /> Revisados cada día
          </span>
        </div>
      </div>
    </section>
  );
}
