import Room from "./Room";

export default async function Page({ params }: { params: Promise<{ videoId: string }> }) {
  const { videoId } = await params;
  return <Room videoId={videoId} />;
}
