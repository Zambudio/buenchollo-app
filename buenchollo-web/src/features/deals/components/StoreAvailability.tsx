import { Link } from "@tanstack/react-router";

export function StoreAvailability({
  store,
  linked = true,
  inStock = true,
}: {
  store: { id: string; name: string; slug: string };
  linked?: boolean;
  /** Sin stock en la última comprobación: no se puede decir «Disponible». */
  inStock?: boolean;
}) {
  return (
    <span className="store availability meta">
      <span>{inStock ? "Disponible en" : "Tienda:"}</span>
      {linked ? (
        <Link
          to="/explorar"
          search={{ store: store.id }}
          aria-label={`Ver chollos de ${store.name}`}
        >
          {store.name}
        </Link>
      ) : (
        <span className="text-cyan-glow">{store.name}</span>
      )}
    </span>
  );
}
