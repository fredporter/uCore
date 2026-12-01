-- Read-only full dump for the contacts snapshot: id, name, note, emails, phones, groups.
tell application "Contacts"
	set theIDs to id of every person
	set theNames to name of every person
	set theOrgs to organization of every person
	set theJobs to job title of every person
	set theNotes to note of every person
	set theEmails to value of emails of every person
	set thePhones to value of phones of every person
	set groupIDs to id of every group
	set groupNames to name of every group
	set membership to {}
	repeat with groupIndex from 1 to (count of groupIDs)
		set memberIDs to id of people of group groupIndex
		set end of membership to memberIDs
	end repeat
end tell
set listSeparator to (ASCII character 30)
set AppleScript's text item delimiters to listSeparator
set rows to {}
repeat with index from 1 to (count of theIDs)
	set emailList to item index of theEmails
	set phoneList to item index of thePhones
	set noteText to item index of theNotes
	if emailList is missing value then set emailList to {}
	if phoneList is missing value then set phoneList to {}
	if noteText is missing value then set noteText to ""
	set nameText to item index of theNames
	if nameText is missing value then set nameText to ""
	set orgText to item index of theOrgs
	if orgText is missing value then set orgText to ""
	set jobText to item index of theJobs
	if jobText is missing value then set jobText to ""
	set orgText to my tidy(orgText)
	set jobText to my tidy(jobText)
	set cleanNote to my tidy(noteText)
	set memberGroups to {}
	repeat with groupIndex from 1 to (count of groupIDs)
		if (item groupIndex of membership) contains (item index of theIDs) then
			set end of memberGroups to (item groupIndex of groupIDs)
		end if
	end repeat
	-- Delimiters must be reset here: the tidy handler above clears them.
	set AppleScript's text item delimiters to listSeparator
	set emailsText to emailList as text
	set phonesText to phoneList as text
	set groupsText to memberGroups as text
	set AppleScript's text item delimiters to ""
	set rowText to (item index of theIDs) & tab & nameText & tab & orgText & tab & jobText & tab & cleanNote & tab & emailsText & tab & phonesText & tab & groupsText
	set end of rows to rowText
end repeat
set AppleScript's text item delimiters to linefeed
set output to rows as text
set AppleScript's text item delimiters to ""
set groupText to ""
repeat with groupIndex from 1 to (count of groupIDs)
	set groupText to groupText & (item groupIndex of groupIDs) & tab & (item groupIndex of groupNames) & linefeed
end repeat
return output & (ASCII character 31) & groupText

on tidy(value)
	set textValue to value as text
	set AppleScript's text item delimiters to {linefeed, return, tab}
	set parts to text items of textValue
	set AppleScript's text item delimiters to " "
	set resultText to parts as text
	set AppleScript's text item delimiters to ""
	return resultText
end tidy
