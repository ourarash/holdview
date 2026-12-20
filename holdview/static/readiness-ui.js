const instructions = {
  Merrill: {positions:"Export the account’s Holdings file from Merrill. For a complete refresh, include Unrealized Gain/Loss Tax Lots with the same close-of-business date.", lots:"Export Unrealized Gain/Loss Tax Lots for this account. Use the same close-of-business date as Holdings; import the matching Holdings file too if the date has changed."},
  Fidelity: {positions:'On Fidelity, open Positions and choose Download. The export can include multiple accounts; review the accounts and dates before importing.', lots:'Open each affected holding on Fidelity’s Positions page and choose Download tax lots. Include all lots for each holding you update, with the same as-of date as positions.'},
  Schwab: {positions:'On Schwab, open Accounts → Positions and choose Export. Download current positions for this account.', lots:'Download the affected holdings’ tax-lot details. Use the same as-of date as positions. If the export is not recognized, use Other CSV / manual mapping with the lots template.'},
  Vanguard: {positions:'From Vanguard’s Download center, choose a spreadsheet-compatible CSV file and include this account. Check the holdings date before importing.', lots:'Vanguard’s Download center positions file does not supply tax lots. Use Other CSV / manual mapping with the lots template, supplying all lots for this account and their as-of date.'},
  HSBC: {positions:'In NetXInvestor, export this account’s Holdings to Excel.', lots:'In NetXInvestor, export this account’s Unrealized Gain/Loss to Excel. Use the same as-of date as positions.'},
};
export function importInstructions(context) {
  return instructions[context.broker]?.[context.kind] || `Download a complete ${context.kind==='lots'?'tax-lot':'positions'} export for this account. Review the account and as-of date before importing.`;
}
