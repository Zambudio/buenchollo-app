import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HomeHero } from "./HomeHero";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children, ...props }: { to: string; children: React.ReactNode }) => (
    <a href={to} {...props}>
      {children}
    </a>
  ),
}));

describe("HomeHero", () => {
  it("presenta la propuesta de marca y lleva al explorador", () => {
    const { container } = render(<HomeHero />);

    expect(
      screen.getByRole("heading", { name: /La tecnología que quieres. Al precio más bajo./i }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ver los chollos/i })).toHaveAttribute(
      "href",
      "/explorar",
    );
    expect(container.querySelector(".home-hero-art")).toHaveAttribute(
      "src",
      "/images/home-hero-neon.jpg",
    );
  });
});
