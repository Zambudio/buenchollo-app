import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { BlogComments } from "@/features/blog/components/public/BlogComments";
import { Comments } from "@/features/deals/components/Comments";

const list = vi.hoisted(() => vi.fn());
vi.mock("@/services/api/comments", () => ({ commentsApi: { list } }));
vi.mock("@/services/api/blogComments", () => ({ blogCommentsApi: { list } }));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: { id: "u1" }, isAdmin: false }) }));

describe("al cambiar de ficha", () => {
  it.each([
    ["chollo", (id: string) => <Comments dealId={id} />],
    ["artículo", (id: string) => <BlogComments postId={id} />],
  ])("los comentarios de un %s no arrastran el borrador al siguiente", async (_name, thread) => {
    list.mockResolvedValue([]);
    const { rerender } = render(thread("uno"));
    const draft = () => screen.getByPlaceholderText(/Comparte tu opinión/);
    await userEvent.type(draft(), "A medias");
    expect(draft()).toHaveValue("A medias");
    rerender(thread("dos"));
    expect(draft()).toHaveValue("");
  });
});
