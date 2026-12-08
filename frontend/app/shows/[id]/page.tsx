import ShowBooking from "./ShowBooking";

export default async function Page({ params }: PageProps<"/shows/[id]">) {
  const { id } = await params;
  return <ShowBooking showId={id} />;
}
