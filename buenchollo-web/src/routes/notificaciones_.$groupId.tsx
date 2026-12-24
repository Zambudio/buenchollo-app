import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { Layout } from "@/components/layout/Layout";
import { DealResults } from "@/features/deals/components/DealResults";
import { useGroupedDeals } from "@/features/notifications/hooks/useNotifications";
import { useAuth } from "@/hooks/useAuth";
import { useRequireLogin } from "@/hooks/useRequireLogin";
import { favoritesApi } from "@/services/api/deals";

export const Route = createFileRoute("/notificaciones_/$groupId")({
  component: GroupedDealsPage,
  head: () => ({
    meta: [
      { title: "Chollos de tus alertas · BuenChollo Tech" },
      { name: "robots", content: "noindex, nofollow" },
    ],
  }),
});

function GroupedDealsPage() {
  const { groupId } = Route.useParams();
  const { data: deals = [], isPending, isError } = useGroupedDeals(groupId);
  const { user } = useAuth();
  const { data: favorites = [] } = useQuery({
    queryKey: ["favorites", "list"],
    queryFn: () => favoritesApi.getFavorites(),
    enabled: !!user,
  });

  useRequireLogin();

  return (
    <Layout>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8">
        <Link to="/notificaciones" className="font-mono text-cyan-glow text-xs mb-2 inline-block">
          &lt; NOTIFICACIONES
        </Link>
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tighter mb-8">
          Más chollos de tus alertas
        </h1>
        {isError ? (
          <p role="alert" className="text-muted-foreground font-mono">
            No se pudieron cargar los chollos. Inténtalo de nuevo en unos minutos.
          </p>
        ) : isPending ? (
          <p className="text-muted-foreground font-mono">Cargando...</p>
        ) : deals.length === 0 ? (
          <p className="text-muted-foreground font-mono">Estos chollos ya no están disponibles.</p>
        ) : (
          <DealResults
            deals={deals}
            favIds={new Set(favorites.map((deal) => deal.id))}
            loading={false}
          />
        )}
      </div>
    </Layout>
  );
}
