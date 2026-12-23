import type { TelegramChannel } from "@/services/api/telegram";

/** El canal que se propone: el principal, por su tipo. Vacío si no se sabe cuál es, para que se elija a mano. */
export function defaultChannelId(channels: readonly TelegramChannel[]): string {
  return channels.find((channel) => channel.kind === "main")?.id ?? "";
}

const AUDIENCE: Record<TelegramChannel["kind"], string> = {
  main: "principal, lo ven los suscriptores",
  admin: "solo administración",
};

/** Nombre del canal y quién lo ve. */
export function channelLabel(channel: TelegramChannel): string {
  const audience = AUDIENCE[channel.kind];
  return audience ? `${channel.name} (${audience})` : channel.name;
}

/** Con foto, el texto va en el pie, y ahí el bot no admite más. */
export const MAX_CAPTION_LENGTH = 1024;

/** Motivo por el que el texto no se puede enviar con foto, o null. */
export function captionProblem(text: string, hasImage: boolean): string | null {
  const length = text.trim().length;
  if (!hasImage || length <= MAX_CAPTION_LENGTH) return null;
  return `El mensaje tiene ${length} caracteres y, con foto, Telegram admite ${MAX_CAPTION_LENGTH}: acórtalo`;
}
