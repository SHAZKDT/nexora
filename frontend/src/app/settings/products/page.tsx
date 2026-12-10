import { ProductsCard } from "@/components/products";
import { PageHeader } from "@/components/ui";

export default function ProductsPage() {
  return (
    <>
      <PageHeader
        title="Products and services"
        description="What we sell. Lead qualification scores product relevance against this list, and opportunity discovery only suggests these offerings."
      />
      <ProductsCard />
    </>
  );
}
