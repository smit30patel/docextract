import { Suspense } from "react";
import { notFound } from "next/navigation";
import { JobReview, ReviewSkeleton } from "@/components/job-review";

export const metadata = { title: "Review extraction · DocExtract" };

// The page itself is synchronous: the static shell renders at once and the job
// (fetched and polled in the browser) streams in once the route param resolves.
export default function JobPage({ params }: PageProps<"/jobs/[id]">) {
  return (
    <Suspense fallback={<ReviewSkeleton />}>
      {params.then(({ id }) => {
        const jobId = Number(id);
        if (!Number.isInteger(jobId) || jobId <= 0) notFound();
        return <JobReview id={jobId} />;
      })}
    </Suspense>
  );
}
