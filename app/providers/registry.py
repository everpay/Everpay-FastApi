from app.providers.adapters import BounceAdapter,CregisAdapter,MakaPayAdapter,Paygate10Adapter,SmartFastPayAdapter,TyltOpenBankingAdapter
ADAPTERS={"bounce":BounceAdapter(),"cregis":CregisAdapter(),"makapay":MakaPayAdapter(),"paygate10":Paygate10Adapter(),"smartfastpay":SmartFastPayAdapter(),"tylt_openbanking":TyltOpenBankingAdapter()}
PROVIDER_COVERAGE={
 **{n:{"state":"ported_hosted_adapter","executable":True} for n in ADAPTERS},
 **{n:{"state":"requires_vgs_pci_vault_adapter","executable":False} for n in ("shieldhub","brokerpay","circoflows","pixelpay","plgin","asteria","mondo")},
 **{n:{"state":"supabase_edge_function_dependency_not_ported","executable":False} for n in ("matrix","pacopay","prometeo","dcbank","plaid")},
}
def get_adapter(name:str): return ADAPTERS.get(name.strip().lower())
