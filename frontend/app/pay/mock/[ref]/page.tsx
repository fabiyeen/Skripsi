import MockPay from "./MockPay";

export default async function Page({ params }: PageProps<"/pay/mock/[ref]">) {
  const { ref } = await params;
  return <MockPay gatewayRef={ref} />;
}
