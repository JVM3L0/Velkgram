import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["MeOut"];
export type User = Schemas["UserOut"];
export type Feed = Schemas["FeedOut"];
export type OfferCard = Schemas["OfferCardOut"];
export type Peer = Schemas["PeerOut"];
export type Filters = Schemas["FiltersOut"];
export type NewCount = Schemas["NewCountOut"];
export type Theme = Me["theme"];
