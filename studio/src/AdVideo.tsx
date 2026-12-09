import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export const FPS = 30;
const HOOK_SECONDS = 2;
const CTA_SECONDS = 3;

export type Brand = { primary: string; ink: string; background: string; surface: string; heading: string };
export type SceneProps = { seconds: number; on_screen_text: string };
export type AdVideoProps = { product: string; hook: string; scenes: SceneProps[]; cta: string; brand: Brand };

export const totalSeconds = (p: AdVideoProps) =>
  HOOK_SECONDS + p.scenes.reduce((sum, s) => sum + Math.max(1, s.seconds), 0) + CTA_SECONDS;

const Caption: React.FC<{ text: string; brand: Brand; big?: boolean; accent?: boolean }> = ({ text, brand, big, accent }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 14 } });
  const opacity = interpolate(frame, [0, 6], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: 80, backgroundColor: accent ? brand.primary : brand.surface }}>
      <div
        style={{
          fontFamily: brand.heading,
          fontSize: big ? 110 : 84,
          fontWeight: 700,
          lineHeight: 1.15,
          textAlign: "center",
          color: accent ? "#FFFFFF" : brand.ink,
          opacity,
          transform: `scale(${0.85 + 0.15 * pop})`,
        }}
      >
        {text}
      </div>
    </AbsoluteFill>
  );
};

const Chrome: React.FC<{ product: string; brand: Brand }> = ({ product, brand }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const progress = frame / Math.max(1, durationInFrames - 1);
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", top: 120, width: "100%", textAlign: "center", fontFamily: brand.heading,
        fontSize: 40, letterSpacing: 4, textTransform: "uppercase", color: brand.primary, fontWeight: 700 }}>
        {product}
      </div>
      <div style={{ position: "absolute", bottom: 140, left: 120, right: 120, height: 10, borderRadius: 5, background: "rgba(0,0,0,0.08)" }}>
        <div style={{ width: `${progress * 100}%`, height: "100%", borderRadius: 5, background: brand.primary }} />
      </div>
    </AbsoluteFill>
  );
};

export const AdVideo: React.FC<AdVideoProps> = (props) => {
  const { brand } = props;
  let from = 0;
  const hook = (
    <Sequence key="hook" from={0} durationInFrames={HOOK_SECONDS * FPS}>
      <Caption text={props.hook} brand={brand} big />
    </Sequence>
  );
  from = HOOK_SECONDS * FPS;
  const scenes = props.scenes.map((s, i) => {
    const length = Math.round(Math.max(1, s.seconds) * FPS);
    const seq = (
      <Sequence key={i} from={from} durationInFrames={length}>
        <Caption text={s.on_screen_text} brand={brand} />
      </Sequence>
    );
    from += length;
    return seq;
  });
  return (
    <AbsoluteFill style={{ backgroundColor: brand.background }}>
      {hook}
      {scenes}
      <Sequence from={from} durationInFrames={CTA_SECONDS * FPS}>
        <Caption text={`${props.cta} · ${props.product}`} brand={brand} accent />
      </Sequence>
      <Chrome product={props.product} brand={brand} />
    </AbsoluteFill>
  );
};
