import {
  CustomerFeedbackTab,
  CustomerFollowupsTab,
  CustomerHistoryTab,
  CustomerInteractionsTab,
  CustomerNotesTab,
} from '../src/features/experience/CustomerExperienceTabs';

export function CustomerExperienceTabsHarness() {
  const cid = '11111111-1111-4111-8111-111111111111';
  return (
    <div>
      <CustomerHistoryTab customerId={cid} />
      <CustomerInteractionsTab customerId={cid} />
      <CustomerNotesTab customerId={cid} />
      <CustomerFollowupsTab customerId={cid} />
      <CustomerFeedbackTab customerId={cid} />
    </div>
  );
}
