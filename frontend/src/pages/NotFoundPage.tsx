import { Link } from "react-router-dom";
import { Button } from "../shared/components/Button";
import { EmptyState } from "../shared/components/Feedback";
import { AppShell } from "../shared/layout/AppShell";

export function NotFoundPage() {
  return (
    <AppShell pageTitle="Page Not Found">
      <EmptyState
        title="Page not found"
        description="The requested route does not exist or is not yet implemented in this foundation phase."
        action={
          <Link to="/">
            <Button variant="primary">Return to Overview</Button>
          </Link>
        }
      />
    </AppShell>
  );
}
