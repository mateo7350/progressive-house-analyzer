// React side of app/playbackRate.ts: the shared playback speed, re-rendering the caller when any player changes it.
import { useSyncExternalStore } from 'react'
import { getPlaybackRate, subscribePlaybackRate, type PlaybackRate } from './playbackRate'

export function usePlaybackRate(): PlaybackRate {
  return useSyncExternalStore(subscribePlaybackRate, getPlaybackRate, getPlaybackRate)
}
