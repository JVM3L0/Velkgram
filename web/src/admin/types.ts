import type { components } from "../api/schema";

type Schemas = components["schemas"];

export type Channel = Schemas["ChannelOut"];
export type SystemStatus = Schemas["SystemStatusOut"];
export type AdminUser = Schemas["AdminUserOut"];
export type GeneratedPassword = Schemas["GeneratedPasswordOut"];
export type TestResults = Schemas["TestResultsOut"];
