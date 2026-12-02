/**
 * Layer map - re-exported from GridCore, not copied.
 *
 * This file used to be a 98-line mirror: types, `isLayerMap` and the projection helpers.
 * It drifted the moment GridCore grew - the copy still validated `ucode-layer-map-v2`
 * while GridCore moved to v3 with per-cell elevation, so the frontend would have rejected
 * a seed the library accepts. One source of truth; nothing here to keep in step.
 */
export * from "@udos/gridcore/seeds/layer-map";
