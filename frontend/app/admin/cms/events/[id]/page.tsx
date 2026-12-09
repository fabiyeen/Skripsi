import EventEditor from "./EventEditor";

export default async function Page({ params }: PageProps<"/admin/cms/events/[id]">) {
  const { id } = await params;
  return <EventEditor eventId={id} />;
}
