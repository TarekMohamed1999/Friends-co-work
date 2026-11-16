import { Hourglass } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { EmptyState, PageHeader } from '@/components/states'

export default function ComingSoonPage({ titleKey }: { titleKey: string }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t(titleKey)} />
      <EmptyState icon={Hourglass} title={t('coming.title')} text={t('coming.text')} />
    </div>
  )
}
