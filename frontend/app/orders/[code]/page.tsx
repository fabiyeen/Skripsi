import OrderStatus from "./OrderStatus";

export default async function Page({ params }: PageProps<"/orders/[code]">) {
  const { code } = await params;
  return <OrderStatus code={code} />;
}
