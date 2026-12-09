import React from "react";
import { Composition } from "remotion";
import { AdVideo, AdVideoProps, FPS, totalSeconds } from "./AdVideo";

const sample: AdVideoProps = {
  product: "Example Program",
  hook: "Stop guessing.",
  scenes: [
    { seconds: 3, on_screen_text: "Too much conflicting advice?" },
    { seconds: 3, on_screen_text: "One clear step a day" },
    { seconds: 3, on_screen_text: "10 minutes. That's it." },
  ],
  cta: "Start today",
  brand: { primary: "#1F4FD8", ink: "#16181D", background: "#FFFFFF", surface: "#F4F6FB", heading: "Georgia, serif" },
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="AdVideo"
    component={AdVideo}
    width={1080}
    height={1920}
    fps={FPS}
    durationInFrames={Math.round(totalSeconds(sample) * FPS)}
    defaultProps={sample}
    calculateMetadata={({ props }) => ({ durationInFrames: Math.round(totalSeconds(props) * FPS) })}
  />
);
