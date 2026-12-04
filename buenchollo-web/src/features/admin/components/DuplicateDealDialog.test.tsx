import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DuplicateDealDialog } from "./DuplicateDealDialog";

const base = { id: "d1", slug: "tv", title: "TV 55" };

function renderDialog(existing: Parameters<typeof DuplicateDealDialog>[0]["existing"]) {
  const handlers = {
    onClose: vi.fn(),
    onGoExisting: vi.fn(),
    onOverwrite: vi.fn(),
    onOpenSchedule: vi.fn(),
    onScheduleAgain: vi.fn(),
  };
  render(<DuplicateDealDialog open existing={existing} {...handlers} />);
  return handlers;
}

describe("DuplicateDealDialog", () => {
  it("programado: ofrece ver la programación y no deja programar otra", () => {
    const h = renderDialog({ ...base, state: "scheduled", scheduled_at: "2026-12-06T17:00:00Z" });

    expect(screen.getByText(/chollo ya programado/i)).toBeInTheDocument();
    expect(screen.getByText(/a las 18:00/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /programar de nuevo/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sobrescribir/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /ver programación/i }));
    expect(h.onOpenSchedule).toHaveBeenCalledOnce();
  });

  it("publicado: dice hace cuántos días y ofrece programar de nuevo", () => {
    const publishedAt = new Date(Date.now() - 3 * 24 * 60 * 60 * 1000 - 60_000).toISOString();
    const h = renderDialog({ ...base, state: "published", published_at: publishedAt });

    expect(screen.getByText(/publicado hace 3 días/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /programar de nuevo/i }));
    expect(h.onScheduleAgain).toHaveBeenCalledOnce();
  });

  it("guardado manual sin estado: mantiene sobrescribir e ir al existente", () => {
    const h = renderDialog(base);

    fireEvent.click(screen.getByRole("button", { name: /sobrescribir el existente/i }));
    fireEvent.click(screen.getByRole("button", { name: /ir al chollo existente/i }));
    expect(h.onOverwrite).toHaveBeenCalledOnce();
    expect(h.onGoExisting).toHaveBeenCalledOnce();
    expect(screen.queryByRole("button", { name: /programar de nuevo/i })).not.toBeInTheDocument();
  });
});
