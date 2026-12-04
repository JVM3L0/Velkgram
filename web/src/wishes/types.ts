import type { components } from "../api/schema";

type Schemas = components["schemas"];

export type Wish = Schemas["WishOut"];
// `chart_svg` is in openapi.json but not in the committed schema.d.ts (stale): remove the intersection
// once `pnpm gen:api` is run.
export type WishProduct = Schemas["WishProductOut"] & { chart_svg: string };
export type Match = Schemas["MatchOut"];
export type MatchPage = Schemas["MatchPageOut"];
export type Retro = Schemas["RetroOut"];
export type RangeKey = WishProduct["range"];
