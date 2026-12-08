import { typedApi, unwrap } from "../../../api/typedClient";
import type { LedgerTab } from "./ledgerFormat";

export const PAGE = 50;
const MAX = 200; // the API's largest page

export interface ListFilters { q: string; country: string; limit: number }

export const canShowMore = (f: ListFilters, total: number): boolean => f.limit < Math.min(total, MAX);

export const companyList = async (f: ListFilters) =>
  unwrap(await typedApi.GET("/api/company-list", { params: { query: { q: f.q || undefined, country: f.country || undefined, limit: f.limit } } }));

export const companyLedger = async (ref: string, tab: LedgerTab) =>
  unwrap(await typedApi.GET("/api/companies/{ref}/ledger", { params: { path: { ref }, query: { tab } } }));
