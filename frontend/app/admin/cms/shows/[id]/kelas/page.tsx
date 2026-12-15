import ClassPainter from "./ClassPainter";

export default async function Page({ params }: PageProps<"/admin/cms/shows/[id]/kelas">) {
  const { id } = await params;
  return <ClassPainter showId={id} />;
}
