/**
 * Terms of Service and Privacy Policy shown at /terms and /privacy. VERSION must match app/legal.py VERSION: accepting
 * at registration records that version. Have these texts reviewed by a lawyer before commercial use.
 */
export const LEGAL_VERSION = '2026-11-27';

export type LegalKind = 'terms' | 'privacy';
type Locale = 'en' | 'az' | 'ru';
export interface LegalDocument { title: string; updated: string; sections: { heading: string; body: string[] }[] }

const EN: Record<LegalKind, LegalDocument> = {
  terms: {
    title: 'Terms of Service',
    updated: 'Version 2026-11-27',
    sections: [
      { heading: '1. The service', body: [
        'EXILENS monitors approved public sources (for example public Telegram channels, paste sites, forum feeds, public code and certificate logs) for mentions of the domains your organisation has verified, and reports possible exposures.',
        'A finding is an indication that needs review, not proof of a breach. You decide how to act on it.'] },
      { heading: '2. Your account and workspace', body: [
        'The person who creates a workspace becomes its Owner and confirms that they may act for the organisation. Owners are responsible for the members they add and for keeping credentials secret. We recommend two-factor sign-in for every account.'] },
      { heading: '3. Domains you may monitor', body: [
        'You may only monitor domains and assets that your organisation owns or is authorised to protect. Domain ownership is confirmed with a DNS TXT record before monitoring starts.'] },
      { heading: '4. Acceptable use', body: [
        'You must not use EXILENS to attack, harass or profile people, to access non-public systems, to resell raw data, or to break the law. You must not try to bypass workspace isolation, rate limits or other security controls.',
        'Uploaded leak dumps must be material you are allowed to process for the protection of your own organisation.'] },
      { heading: '5. Data handling', body: [
        'Evidence is stored with indicators masked. Passwords found in sources or dumps are never stored. How we process personal data is described in the Privacy Policy.'] },
      { heading: '6. Availability and changes', body: [
        'We aim for a reliable service but do not guarantee that every exposure will be found or that the service will be uninterrupted. Third-party sources may change or become unavailable. We may change features and will announce material changes to these terms in the application.'] },
      { heading: '7. Liability', body: [
        'To the extent permitted by law, EXILENS is not liable for indirect or consequential losses, or for losses caused by information published by third parties. Nothing in these terms limits liability that cannot be limited by law.'] },
      { heading: '8. Ending the service', body: [
        'You may stop using the service at any time. We may suspend accounts that break these terms. On request we delete the workspace data, except where the law requires us to keep it.'] },
      { heading: '9. Contact', body: ['Questions about these terms can be sent through the contact details published on the EXILENS website.'] },
    ],
  },
  privacy: {
    title: 'Privacy Policy',
    updated: 'Version 2026-11-27',
    sections: [
      { heading: '1. What we process', body: [
        'Account data: name of the organisation, email addresses of members, password hashes (never the passwords), session and security records.',
        'Monitoring data: the domains and assets you register and masked findings from public sources about them (for example a masked email address, the source and the time it was seen). Secret and document fingerprints are hashed in your browser before they are sent.'] },
      { heading: '2. Why we process it', body: [
        'To provide the service you requested: authentication, monitoring, alerts, reports and support. The legal basis is the contract with your organisation and our legitimate interest in keeping the service secure.'] },
      { heading: '3. What we do not do', body: [
        'We do not sell personal data, use it for advertising, or store passwords found in leaks. Leak dumps are filtered in your browser: only lines that mention your verified domains are sent, and only masked findings are kept.'] },
      { heading: '4. Service providers', body: [
        'The service runs on cloud hosting and may use third-party services you enable (for example Telegram or your webhook). Password breach checks send only a 5-character hash prefix (k-anonymity).'] },
      { heading: '5. Retention', body: [
        'Workspace data is kept while the workspace is active and deleted on request or after the contract ends, unless the law requires longer retention. Sessions expire after 20 minutes of inactivity or 8 hours.'] },
      { heading: '6. Security', body: [
        'Data is encrypted in transit; provider credentials and webhook addresses are encrypted at rest; workspaces are isolated from each other; two-factor sign-in is available for every account.'] },
      { heading: '7. Your rights', body: [
        'Depending on the applicable law (including the Law of the Republic of Azerbaijan on Personal Data and, where it applies, the GDPR) you may ask for access, correction, deletion or a copy of your personal data, and object to processing. Workspace Owners can correct most data directly in the application.'] },
      { heading: '8. Contact', body: ['Privacy requests can be sent through the contact details published on the EXILENS website.'] },
    ],
  },
};

const AZ: Record<LegalKind, LegalDocument> = {
  terms: {
    title: 'İstifadə şərtləri',
    updated: 'Versiya 2026-11-27',
    sections: [
      { heading: '1. Xidmət', body: [
        'EXILENS təşkilatınızın təsdiqlədiyi domenlərin qeyd olunduğu halları icazə verilmiş açıq mənbələrdə (məsələn, açıq Telegram kanalları, paste saytları, forum lentləri, açıq kod və sertifikat jurnalları) izləyir və mümkün sızmalar barədə məlumat verir.',
        'Tapıntı yoxlanılmalı olan əlamətdir, sızmanın sübutu deyil. Necə hərəkət edəcəyinizə siz qərar verirsiniz.'] },
      { heading: '2. Hesabınız və iş sahəniz', body: [
        'İş sahəsini yaradan şəxs onun Owner-i olur və təşkilat adından hərəkət etmək hüququnu təsdiq edir. Owner əlavə etdiyi üzvlərə və giriş məlumatlarının məxfiliyinə cavabdehdir. Hər hesab üçün iki faktorlu girişi tövsiyə edirik.'] },
      { heading: '3. İzlənə bilən domenlər', body: [
        'Yalnız təşkilatınıza məxsus olan və ya qorumağa səlahiyyətiniz olan domen və aktivləri izləyə bilərsiniz. Domen sahibliyi izləmə başlamazdan əvvəl DNS TXT qeydi ilə təsdiqlənir.'] },
      { heading: '4. Qəbul edilən istifadə', body: [
        'EXILENS-dən insanlara hücum, təqib və ya profil yaratmaq, açıq olmayan sistemlərə daxil olmaq, xam məlumatı yenidən satmaq və ya qanunu pozmaq üçün istifadə etmək olmaz. İş sahələrinin təcridini, limitləri və digər təhlükəsizlik tədbirlərini keçməyə cəhd etmək qadağandır.',
        'Yüklənən sızma faylları təşkilatınızın qorunması üçün emal etməyə icazəniz olan materiallar olmalıdır.'] },
      { heading: '5. Məlumatların emalı', body: [
        'Sübutlar göstəricilər maskalanmış şəkildə saxlanılır. Mənbələrdə və ya fayllarda tapılan şifrələr heç vaxt saxlanılmır. Şəxsi məlumatların emalı Məxfilik siyasətində təsvir olunub.'] },
      { heading: '6. Əlçatanlıq və dəyişikliklər', body: [
        'Etibarlı xidmət göstərməyə çalışırıq, lakin hər sızmanın tapılacağına və xidmətin fasiləsiz olacağına zəmanət vermirik. Üçüncü tərəf mənbələri dəyişə və ya əlçatmaz ola bilər. Funksiyaları dəyişə bilərik; şərtlərdəki mühüm dəyişiklikləri tətbiqdə elan edəcəyik.'] },
      { heading: '7. Məsuliyyət', body: [
        'Qanunun icazə verdiyi həddə EXILENS dolayı zərərlərə və üçüncü tərəflərin dərc etdiyi məlumatların səbəb olduğu itkilərə görə məsuliyyət daşımır. Bu şərtlər qanunla məhdudlaşdırıla bilməyən məsuliyyəti məhdudlaşdırmır.'] },
      { heading: '8. Xidmətin dayandırılması', body: [
        'Xidmətdən istənilən vaxt imtina edə bilərsiniz. Bu şərtləri pozan hesabları dayandıra bilərik. Qanun saxlanmasını tələb etmədikdə, sorğunuzla iş sahəsinin məlumatlarını silirik.'] },
      { heading: '9. Əlaqə', body: ['Bu şərtlərlə bağlı suallarınızı EXILENS saytında dərc olunan əlaqə vasitələri ilə göndərə bilərsiniz.'] },
    ],
  },
  privacy: {
    title: 'Məxfilik siyasəti',
    updated: 'Versiya 2026-11-27',
    sections: [
      { heading: '1. Hansı məlumatları emal edirik', body: [
        'Hesab məlumatları: təşkilatın adı, üzvlərin e-poçt ünvanları, şifrə hash-ləri (şifrələrin özü yox), sessiya və təhlükəsizlik qeydləri.',
        'İzləmə məlumatları: qeyd etdiyiniz domen və aktivlər, onlar haqqında açıq mənbələrdən maskalanmış tapıntılar (məsələn, maskalanmış e-poçt, mənbə və görülmə vaxtı). Sirr və sənəd izləri göndərilməzdən əvvəl brauzerinizdə hash-lənir.'] },
      { heading: '2. Niyə emal edirik', body: [
        'İstədiyiniz xidməti göstərmək üçün: autentifikasiya, izləmə, xəbərdarlıqlar, hesabatlar və dəstək. Hüquqi əsas təşkilatınızla müqavilə və xidmətin təhlükəsizliyinə dair qanuni marağımızdır.'] },
      { heading: '3. Nə etmirik', body: [
        'Şəxsi məlumatları satmırıq, reklam üçün istifadə etmirik və sızmalarda tapılan şifrələri saxlamırıq. Sızma faylları brauzerinizdə süzülür: yalnız təsdiqlənmiş domenlərinizi qeyd edən sətirlər göndərilir və yalnız maskalanmış tapıntılar saxlanılır.'] },
      { heading: '4. Xidmət təminatçıları', body: [
        'Xidmət bulud hostinqində işləyir və aktivləşdirdiyiniz üçüncü tərəf xidmətlərindən (məsələn, Telegram və ya webhook-unuz) istifadə edə bilər. Şifrə sızması yoxlamaları yalnız 5 simvolluq hash prefiksi göndərir (k-anonimlik).'] },
      { heading: '5. Saxlama müddəti', body: [
        'İş sahəsinin məlumatları o aktiv olduğu müddətdə saxlanılır, qanun daha uzun saxlanmanı tələb etmədikdə sorğu ilə və ya müqavilə bitdikdən sonra silinir. Sessiyalar 20 dəqiqəlik fəaliyyətsizlikdən və ya 8 saatdan sonra bitir.'] },
      { heading: '6. Təhlükəsizlik', body: [
        'Məlumatlar ötürülərkən şifrələnir; provayder açarları və webhook ünvanları şifrələnmiş saxlanılır; iş sahələri bir-birindən təcrid olunub; hər hesab üçün iki faktorlu giriş mövcuddur.'] },
      { heading: '7. Hüquqlarınız', body: [
        'Tətbiq olunan qanunvericiliyə (o cümlədən "Fərdi məlumatlar haqqında" Azərbaycan Respublikasının Qanunu və tətbiq olunduğu hallarda GDPR) əsasən şəxsi məlumatlarınıza çıxış, onların düzəldilməsi, silinməsi və ya surətinin verilməsini tələb edə və emala etiraz edə bilərsiniz. Owner-lər məlumatların çoxunu birbaşa tətbiqdə düzəldə bilər.'] },
      { heading: '8. Əlaqə', body: ['Məxfiliklə bağlı sorğuları EXILENS saytında dərc olunan əlaqə vasitələri ilə göndərə bilərsiniz.'] },
    ],
  },
};

const RU: Record<LegalKind, LegalDocument> = {
  terms: {
    title: 'Условия использования',
    updated: 'Версия 2026-11-27',
    sections: [
      { heading: '1. Сервис', body: [
        'EXILENS отслеживает упоминания доменов, подтверждённых вашей организацией, в разрешённых публичных источниках (например, публичные Telegram-каналы, paste-сайты, ленты форумов, публичный код и журналы сертификатов) и сообщает о возможных утечках.',
        'Находка — это признак, требующий проверки, а не доказательство утечки. Решение о действиях принимаете вы.'] },
      { heading: '2. Учётная запись и рабочее пространство', body: [
        'Создатель рабочего пространства становится его владельцем (Owner) и подтверждает право действовать от имени организации. Владелец отвечает за добавленных участников и за сохранность учётных данных. Мы рекомендуем двухфакторный вход для каждой учётной записи.'] },
      { heading: '3. Какие домены можно отслеживать', body: [
        'Отслеживать можно только домены и активы, которые принадлежат вашей организации или которые вы уполномочены защищать. Владение доменом подтверждается DNS-записью TXT до начала мониторинга.'] },
      { heading: '4. Допустимое использование', body: [
        'Запрещается использовать EXILENS для атак, преследования или профилирования людей, доступа к непубличным системам, перепродажи сырых данных или нарушения закона. Запрещено пытаться обойти изоляцию рабочих пространств, ограничения и другие меры безопасности.',
        'Загружаемые дампы должны быть материалами, которые вам разрешено обрабатывать для защиты своей организации.'] },
      { heading: '5. Обработка данных', body: [
        'Доказательства хранятся с замаскированными индикаторами. Пароли из источников или дампов никогда не сохраняются. Обработка персональных данных описана в Политике конфиденциальности.'] },
      { heading: '6. Доступность и изменения', body: [
        'Мы стремимся к надёжной работе, но не гарантируем обнаружение каждой утечки и бесперебойность сервиса. Сторонние источники могут меняться или становиться недоступными. Мы можем менять функции и сообщим о существенных изменениях условий в приложении.'] },
      { heading: '7. Ответственность', body: [
        'В пределах, допускаемых законом, EXILENS не несёт ответственности за косвенные убытки и за убытки, вызванные информацией, опубликованной третьими лицами. Условия не ограничивают ответственность, которую нельзя ограничить по закону.'] },
      { heading: '8. Прекращение', body: [
        'Вы можете прекратить пользоваться сервисом в любое время. Мы можем заблокировать учётные записи, нарушающие условия. По запросу мы удаляем данные рабочего пространства, если закон не требует их хранения.'] },
      { heading: '9. Контакты', body: ['Вопросы об условиях можно отправить через контакты, опубликованные на сайте EXILENS.'] },
    ],
  },
  privacy: {
    title: 'Политика конфиденциальности',
    updated: 'Версия 2026-11-27',
    sections: [
      { heading: '1. Какие данные мы обрабатываем', body: [
        'Данные учётных записей: название организации, адреса электронной почты участников, хэши паролей (не сами пароли), записи о сессиях и безопасности.',
        'Данные мониторинга: зарегистрированные вами домены и активы и замаскированные находки о них из публичных источников (например, замаскированный адрес, источник и время обнаружения). Отпечатки секретов и документов хэшируются в вашем браузере до отправки.'] },
      { heading: '2. Зачем мы их обрабатываем', body: [
        'Чтобы оказывать запрошенный сервис: аутентификация, мониторинг, оповещения, отчёты и поддержка. Правовое основание — договор с вашей организацией и наш законный интерес в безопасности сервиса.'] },
      { heading: '3. Чего мы не делаем', body: [
        'Мы не продаём персональные данные, не используем их для рекламы и не храним пароли из утечек. Дампы фильтруются в вашем браузере: отправляются только строки с вашими подтверждёнными доменами, сохраняются только замаскированные находки.'] },
      { heading: '4. Поставщики услуг', body: [
        'Сервис работает в облачном хостинге и может использовать подключённые вами сторонние сервисы (например, Telegram или ваш webhook). Проверка паролей по утечкам отправляет только 5-символьный префикс хэша (k-анонимность).'] },
      { heading: '5. Срок хранения', body: [
        'Данные рабочего пространства хранятся, пока оно активно, и удаляются по запросу или после окончания договора, если закон не требует более длительного хранения. Сессии истекают после 20 минут бездействия или через 8 часов.'] },
      { heading: '6. Безопасность', body: [
        'Данные шифруются при передаче; ключи провайдеров и адреса webhook хранятся в зашифрованном виде; рабочие пространства изолированы друг от друга; для каждой учётной записи доступен двухфакторный вход.'] },
      { heading: '7. Ваши права', body: [
        'В зависимости от применимого права (включая Закон Азербайджанской Республики «О персональных данных» и, где применимо, GDPR) вы можете запросить доступ, исправление, удаление или копию своих персональных данных и возразить против обработки. Владельцы могут исправить большую часть данных прямо в приложении.'] },
      { heading: '8. Контакты', body: ['Запросы о конфиденциальности можно отправить через контакты, опубликованные на сайте EXILENS.'] },
    ],
  },
};

const DOCUMENTS: Record<Locale, Record<LegalKind, LegalDocument>> = { en: EN, az: AZ, ru: RU };

export function legalDocument(kind: LegalKind, locale: string): LegalDocument {
  return (DOCUMENTS[locale as Locale] ?? EN)[kind];
}
