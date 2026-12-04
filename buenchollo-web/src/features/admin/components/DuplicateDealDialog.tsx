/** Diálogo de conflicto 409 DUPLICATE_DEAL del admin (TD-03).
 *
 *  Desde el autorrelleno, el backend dice en qué estado está el chollo:
 *  programado (se abre su programación, nunca se programa otra) o publicado
 *  (se puede «Programar de nuevo» con los datos recién traídos). */
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import type { ExistingDealConflict } from "@/services/api/deals";
import { duplicateMessage } from "../duplicate-deal";

interface Props {
  readonly existing: ExistingDealConflict | undefined;
  readonly open: boolean;
  readonly busy?: boolean;
  readonly onClose: () => void;
  readonly onGoExisting: () => void;
  readonly onOverwrite?: () => void;
  readonly onOpenSchedule?: () => void;
  readonly onScheduleAgain?: () => void;
}

const TITLES = {
  scheduled: "Chollo ya programado",
  published: "Chollo ya publicado",
} as const;

const secondary =
  "px-4 py-2 font-mono text-xs uppercase border border-surface-600 hover:border-foreground transition-colors disabled:opacity-50";
const outline =
  "px-4 py-2 font-mono text-xs uppercase border border-cyan-glow text-cyan-glow hover:bg-cyan-glow hover:text-surface-900 transition-colors disabled:opacity-50";
const primary =
  "px-4 py-2 font-mono text-xs font-bold uppercase bg-cyan-glow text-surface-900 hover:bg-foreground transition-colors disabled:opacity-50";

export function DuplicateDealDialog({
  existing,
  open,
  busy = false,
  onClose,
  onGoExisting,
  onOverwrite,
  onOpenSchedule,
  onScheduleAgain,
}: Props) {
  const state = existing?.state;
  return (
    <AlertDialog
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{state ? TITLES[state] : "Chollo duplicado"}</AlertDialogTitle>
          <AlertDialogDescription>
            {existing ? duplicateMessage(existing) : ""}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="flex flex-col gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} className={secondary}>
            Cancelar
          </button>
          {state === "scheduled" ? (
            onOpenSchedule && (
              <button type="button" onClick={onOpenSchedule} className={primary}>
                Ver programación
              </button>
            )
          ) : (
            <button type="button" onClick={onGoExisting} className={outline}>
              Ir al chollo existente
            </button>
          )}
          {state === "published" && onScheduleAgain && (
            <button type="button" onClick={onScheduleAgain} disabled={busy} className={primary}>
              {busy ? "Buscando…" : "Programar de nuevo"}
            </button>
          )}
          {!state && onOverwrite && (
            <button
              type="button"
              onClick={onOverwrite}
              className="px-4 py-2 font-mono text-xs uppercase bg-alert-red text-white hover:opacity-90 transition-opacity"
            >
              Sobrescribir el existente
            </button>
          )}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
