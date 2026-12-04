import { NO_FILTERS, activeCount, filterQuery, parseFilters, serializeFilters } from "./filters";

test("filters round trip through the URL", () => {
  const filters = {
    q: "monitor",
    min: 100000,
    max: 250000,
    stores: ["amazon", "kabum"],
    priced: true,
    channel: "-1001234567890123456",
  };
  const params = serializeFilters(filters);
  expect(parseFilters(new URLSearchParams(params.toString()))).toEqual(filters);
});

test("no filters give an empty query string", () => {
  expect(serializeFilters(NO_FILTERS).toString()).toBe("");
  expect(parseFilters(new URLSearchParams(""))).toEqual(NO_FILTERS);
});

test("a malformed price is ignored and stores are deduplicated", () => {
  const f = parseFilters(new URLSearchParams("min=abc&max=-5&store=a&store=a&store="));
  expect(f.min).toBeNull();
  expect(f.max).toBeNull();
  expect(f.stores).toEqual(["a"]);
});

test("a channel id stays a string", () => {
  const big = "-9007199254740993";
  expect(parseFilters(new URLSearchParams(`channel=${big}`)).channel).toBe(big);
});

test("the API query repeats stores and leaves empty filters out", () => {
  expect(filterQuery({ ...NO_FILTERS, stores: ["a", "b"], priced: true })).toMatchObject({
    store: ["a", "b"],
    priced: true,
    min: null,
  });
  expect(filterQuery(NO_FILTERS).priced).toBeNull();
});

test("the active count ignores the search text", () => {
  expect(activeCount({ ...NO_FILTERS, q: "tv" })).toBe(0);
  expect(activeCount({ ...NO_FILTERS, min: 1, max: 2, priced: true })).toBe(2);
});
