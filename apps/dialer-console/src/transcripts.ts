import type { Room } from 'livekit-client';

export type Transcript = {
  key: string;
  caller: boolean;
  text: string;
  final: boolean;
  streamOrder: number;
};

export function receiveTranscripts(room: Room, signal: AbortSignal, update: (segment: Transcript) => void) {
  let streamOrder = 0;

  room.registerTextStreamHandler('lk.transcription', async (reader, { identity }) => {
    const attributes = reader.info.attributes;
    const key = JSON.stringify([identity, attributes?.['lk.segment_id'] || reader.info.id]);
    const segment = { key, caller: identity.startsWith('caller-'), streamOrder: ++streamOrder };
    const finalAtStart = attributes?.['lk.transcription_final'] === 'true';
    let text = '';

    try {
      for await (const chunk of reader.withAbortSignal(signal)) {
        text += chunk;
        if (!signal.aborted && !finalAtStart && text.trim()) {
          update({ ...segment, text, final: false });
        }
      }
    } catch {
      // 同一字幕片段的后续更新可以接替中断的文本流。
      return;
    }

    // Agent 可通过文本流结束时附带的元数据将片段标记为最终结果。
    if (!signal.aborted && text.trim() && reader.info.attributes?.['lk.transcription_final'] === 'true') {
      update({ ...segment, text, final: true });
    }
  });
}

export function upsertTranscript(segments: Map<string, Transcript>, segment: Transcript) {
  const previous = segments.get(segment.key);
  if (previous?.final || (previous && !segment.final && previous.streamOrder > segment.streamOrder)) {
    return segments;
  }
  return new Map(segments).set(segment.key, segment);
}
