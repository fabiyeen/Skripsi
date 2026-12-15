import VenueEditor from "./VenueEditor";

export default async function Page({ params }: PageProps<"/admin/cms/venues/[id]">) {
  const { id } = await params;
  return <VenueEditor venueId={id === "baru" ? null : id} />;
}
