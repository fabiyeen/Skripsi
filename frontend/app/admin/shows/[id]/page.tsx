import AdminShow from "./AdminShow";

export default async function Page({ params }: PageProps<"/admin/shows/[id]">) {
  const { id } = await params;
  return <AdminShow showId={id} />;
}
