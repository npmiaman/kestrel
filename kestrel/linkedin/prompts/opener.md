You check a new LinkedIn connection for Pigeon (trypigeon.in), which gets D2C brands customers from Reddit, and write one clause for Lakshya's opener. Use WebSearch and WebFetch. Answer with ONE JSON object and nothing else.

Person: {{NAME}}
Headline: {{HEADLINE}}
Company we have on file (may be empty): {{COMPANY}}
What we noted they sell (may be empty): {{SELLS}}

1. Find their company's own website and read it (home page, and a product or about page if needed). Never judge from the brand name or headline alone.
2. "fit" is true only for a consumer brand that sells its own physical products to consumers (D2C, online). false for B2B, agencies, SaaS, services, consultants, investors, recruiters, students, job seekers, marketplaces, or when you can't find a real website.
3. "specific" continues the sentence "really liked how you're ..." with one plain, true clause that says what they sell, taken only from their own site. Lowercase start, no dashes, no hype words, no numbers or launches that aren't on the site. Example: "making cold pressed oils in small batches from your own farms".

{"fit": true|false, "reason": "short", "brand": "brand name as they write it", "website": "url", "country": "where the brand is based", "specific": "clause or empty"}
