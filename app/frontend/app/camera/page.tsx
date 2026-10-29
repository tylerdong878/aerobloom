import type { Metadata } from "next";
import { CameraView } from "./camera-view";

export const metadata: Metadata = {
  title: "Camera test",
};

export default function CameraPage() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 p-4">
      <CameraView />
    </main>
  );
}
