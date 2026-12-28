// Response contracts of /api/discover/* and /api/bandcamp-proxy/import (devserver/discover*Plugin.ts, bandcampProxyPlugin.ts).
import { z } from 'zod'
import type { PricingInfo } from '../discover/discoveryProvider'

const str = z.string()

const PricingInfoSchema: z.ZodType<PricingInfo> = z.object({
  status: z.enum(['FREE_NYP', 'MINIMUM_PRICE', 'FIXED_PRICE', 'UNKNOWN']),
  minimumPrice: z.number().optional(),
  setPrice: z.number().optional(),
  currency: str.optional(),
})

const RecommendationApiResultSchema = z.object({
  id: str, title: str, artist: str, sourceUrl: str, tags: z.array(str), pricing: PricingInfoSchema, discoveredBy: z.array(str),
  streamPath: str.optional(), waveformPath: str.optional(),
})
export type RecommendationApiResult = z.infer<typeof RecommendationApiResultSchema>

export const RecommendationsSchema = z.looseObject({
  recommendations: z.array(RecommendationApiResultSchema),
  diagnostics: z.looseObject({ upstreamFailures: z.number().optional(), rateLimited: z.number().optional(), retryAfterSeconds: z.number().optional() }).optional(),
  stopped: z.boolean().optional(),
  error: str.nullish(),
})
export const RecommendationsProgressSchema = z.looseObject({ running: z.boolean(), phase: z.enum(['pages', 'releases']).optional(), done: z.number().optional(), total: z.number().optional() })
export const RecommendationsErrorSchema = z.looseObject({ error: str.nullish() })

const DiscardedItemSchema = z.object({ url: str, title: str, artist: str, discardedAt: str })
export type DiscardedItem = z.infer<typeof DiscardedItemSchema>
export const DiscardedListSchema = z.looseObject({ discarded: z.array(DiscardedItemSchema).optional().transform((v) => v ?? []) })
export const DiscardResultSchema = z.looseObject({})

export const ImportResultSchema = z.looseObject({
  files: z.array(z.looseObject({
    audioPath: str,
    registry: z.looseObject({ registryTrackId: str.optional(), error: str.optional() }).optional(),
  })).optional().transform((v) => v ?? []),
  message: str.nullish(),
  error: str.nullish(),
})
