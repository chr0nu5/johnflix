import test from 'node:test'
import { captions, activeCue } from '../src/captions.ts'

test('VTT and SRT use the media clock and render as text', () => {
  const cues = captions(
    'WEBVTT\n\n00:11.500 --> 00:14.500 align:middle\n<i>Fim</i>\n\n00:00:01,000 --> 00:00:02,000\r\nOi',
  )
  assert.equal(activeCue(cues, 1), 'Oi')
  assert.equal(activeCue(cues, 2), '')
  assert.equal(activeCue(cues, 12), 'Fim')
})
import assert from 'node:assert/strict'
import {
  programme,
  successor,
  remaining,
  elapsed,
  percent,
  listed,
  pilot,
  hasMore,
  results,
} from '../src/catalog.ts'

test('tvOS ordering mixes libraries, excludes empty channels and deduplicates', () => {
  const [a, b, c, d, e, f] = Array.from('abcdef', (hash) => ({ hash, backdrop: hash }))
  const programmeData = programme(
    { hero: a, rails: { recommended: [a, b, c], recently_added: [d], continue_watching: [] } },
    [{ items: [] }, { items: [e, b] }, { items: [f, d] }],
  )
  assert.deepEqual(programmeData.premiere, [a, e, f, b, c])
  assert.deepEqual(programmeData.mix, [a, b, d, c])
  assert.equal(programmeData.channels.length, 2)
})
test('only a non-cyclic episode returned by the API follows a regular screening', () => {
  const next = { hash: 'b' }
  const movie = { hash: 'a', next_episode: next }
  const episode = { ...movie, type: 'episode' }
  assert.equal(successor(movie), undefined)
  assert.equal(successor({ ...episode, hash: 'b' }), undefined)
  assert.deepEqual(successor(episode), { ...next, type: 'episode' })
  assert.equal(successor(episode, []), undefined)
  assert.equal(successor(episode, [movie]), movie)
  assert.equal(remaining(89.1, 100), 11)
  assert.equal(remaining(90, 100), 10)
  for (const n of [0, 79, 100, 101, NaN]) assert.equal(remaining(n, 100), undefined)
})
test('resume reads all three progress shapes and treats a pilot as an episode', () => {
  assert.equal(percent({ duration: 200, progress: { time: 60 } }), 30)
  assert.equal(elapsed({ duration: 500, progress: 20 }), 100)
  assert.equal(elapsed({ duration: 100, progress: 20, current_time: 35 }), 35)
  const show = listed({ series: [{ preview_episode: { hash: 'a' } }] })[0]
  assert.equal(show.type, 'media')
  assert.deepEqual(pilot(show), { type: 'episode', hash: 'a' })
})
test('legacy lists and paginated routes', () => {
  assert.deepEqual(results([1]), [1])
  assert.equal(hasMore([1]), false)
  assert.equal(hasMore({ page: 2, total_pages: 3 }), true)
  assert.equal(hasMore({ next: 'ignore', has_next: false }), false)
  assert.equal(hasMore({ next: 'more' }), true)
})
