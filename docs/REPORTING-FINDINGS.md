# Reporting findings responsibly

A flag from this tool is a lead. It is not a verdict. Follow these steps before you tell anyone.

1. **Check it by hand.** Open the source for each high finding. Confirm the gap is real.
2. **Say what you checked.** Give counts and the method. For example: "412 of 5,000 records have no page field."
3. **Keep the claim small.** Say the data lacks a source link. Do not say the work is wrong unless you checked the work.
4. **Write to the owner first.** Contact the dataset or tool maintainers privately. Give them the report file, the config and the version of this tool. Allow a fair time to reply. Ninety days is common.
5. **Do not post private data.** Never put patient text, credentialed records or personal data in a report, an issue or a screenshot. This tool does not copy record text into reports. Keep it that way.
6. **Say what you do not know.** Name the limits: short records can match by chance, and a missing field may be stored elsewhere.
7. **Credit the source.** Cite the data and the people who made it. Cite this tool and the GORILA Problem paper if you used them.
8. **Medical and safety use.** If a finding touches clinical or safety use, tell the maintainers before you tell the public. Use `critical_use = true` so the report ranks such findings first.
