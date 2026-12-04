import { describe, expect, it } from "vitest";

import { dragCropFrame, FULL_CROP, isFullCrop, MIN_CROP_SIZE } from "./crop-frame";

describe("dragCropFrame", () => {
  it("encoge el marco desde una esquina sin tocar los lados opuestos", () => {
    const crop = dragCropFrame(FULL_CROP, "nw", 0.1, 0.2);
    expect(crop.x).toBeCloseTo(0.1);
    expect(crop.y).toBeCloseTo(0.2);
    expect(crop.width).toBeCloseTo(0.9);
    expect(crop.height).toBeCloseTo(0.8);
  });

  it("mueve solo un lado: proporción libre", () => {
    expect(dragCropFrame(FULL_CROP, "e", -0.3, 0.5)).toEqual({ x: 0, y: 0, width: 0.7, height: 1 });
    expect(dragCropFrame(FULL_CROP, "s", 0.5, -0.4)).toEqual({ x: 0, y: 0, width: 1, height: 0.6 });
  });

  it("no deja que el marco salga de la imagen", () => {
    expect(dragCropFrame(FULL_CROP, "nw", -0.5, -0.5)).toEqual(FULL_CROP);
    expect(dragCropFrame(FULL_CROP, "se", 0.5, 0.5)).toEqual(FULL_CROP);
  });

  it("no baja del tamaño mínimo aunque se cruce el lado opuesto", () => {
    const crop = dragCropFrame(FULL_CROP, "w", 2, 0);
    expect(crop.width).toBeCloseTo(MIN_CROP_SIZE);
    expect(crop.x + crop.width).toBeCloseTo(1);
  });

  it("mueve el marco desde el interior sin cambiar su tamaño ni salir de la imagen", () => {
    const start = { x: 0.2, y: 0.2, width: 0.5, height: 0.4 };
    const moved = dragCropFrame(start, "move", 0.1, -0.1);
    expect(moved.x).toBeCloseTo(0.3);
    expect(moved.y).toBeCloseTo(0.1);
    expect(moved).toMatchObject({ width: 0.5, height: 0.4 });
    expect(dragCropFrame(start, "move", 1, 1)).toEqual({ x: 0.5, y: 0.6, width: 0.5, height: 0.4 });
    expect(dragCropFrame(start, "move", -1, -1)).toEqual({ x: 0, y: 0, width: 0.5, height: 0.4 });
  });

  it("isFullCrop distingue el marco intacto", () => {
    expect(isFullCrop(FULL_CROP)).toBe(true);
    expect(isFullCrop(dragCropFrame(FULL_CROP, "n", 0, 0.1))).toBe(false);
  });
});
