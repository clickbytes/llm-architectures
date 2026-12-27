"""Generate the large Stockroom services from one specification, see LARGE.md.

One list of business areas, entities and operations becomes a layered and a
vertical-slice C# project with the same HTTP behavior. The inventory area starts
from the text of the small services and grows by the same rule as every other
area. The same arguments always give the same bytes.
"""

import argparse
import hashlib
import json
import re
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, deque
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMALL = ROOT / "implementations" / "dotnet"
DESIGNS = ("layered", "vertical-slice")
WIDTH = 120
UNKNOWN = 999999
FEWEST, MOST = 10, 18

# name, type, parameters. A type ending in ! is a key that no two rows share.
# Dates joined by ~ form a period. A late text stays empty until somebody sets it.
ARCHETYPES = {
    "partner": ("Register", ["name text 80", "tradeName text 60"], [
        "taxNumber code! 8-14", "country one pl|de|cz|fr|it", "email mail", "phone text 20", "paymentDays int 0-120",
        "creditCents cents 0-", "preferred flag", "segment one key|regular|trial", "contactName text 60",
        "accountManager late 60", "partnerSince date", "city text 40", "employees int 1-500000"], [
        "active blocked archived; Restrict=block active>blocked/unblock blocked>active; archive active,blocked>archived",
        "prospect approved rejected; Decide=approve prospect>approved/reject prospect>rejected; reopen rejected>prospect",
        "pending active suspended closed; activate pending>active; Hold=suspend active>suspended/resume suspended>active;"
        " close active,suspended>closed"]),
    "person": ("Enroll", ["fullName text 80", "badge code! 4-10"], [
        "email mail", "phone text 20", "hiredOn date", "grade int 1-12", "weeklyHours int 1-48", "department text 60",
        "language one pl|en|de|uk", "remote flag", "mentor late 60", "city text 40", "hourlyCents cents 1-20000",
        "vacationDays int 0-40", "medicalUntil date"], [
        "active on_leave left; TrackAbsence=start-leave active>on_leave/end-leave on_leave>active; leave active,on_leave>left",
        "candidate active inactive; admit candidate>active; SwitchPresence=deactivate active>inactive/reactivate inactive>active",
        "trial employed dismissed; Conclude=employ trial>employed/dismiss trial>dismissed"]),
    "asset": ("Register", ["label text 60", "assetTag code! 4-12"], [
        "model text 60", "serialNumber code 6-20", "location text 60", "purchasedOn date", "valueCents cents 0-",
        "condition one new|good|worn|damaged", "insured flag", "holder late 60", "weightKg int 1-40000",
        "floor int 0-60", "warrantyMonths int 0-120", "inspectedOn date", "yearlyCostCents cents 0-"], [
        "available in_use retired; Transfer=check-out available>in_use/bring-back in_use>available;"
        " retire available>retired",
        "ready in_service scrapped; Operate=start ready>in_service/stop in_service>ready; scrap ready>scrapped",
        "active under_repair disposed; send-to-repair active>under_repair; CloseRepair=finish-repair under_repair>active/"
        "write-off under_repair>disposed"]),
    "stock": ("Add", ["partNumber code! 4-16", "description text 120"], [
        "bin text 20", "reorderLevel int 0-5000", "unitCostCents cents 0-", "hazardous flag", "supplierName text 80",
        "shelfLifeDays int 1-3650", "weightGrams int 1-", "category one consumable|spare|raw|packaging",
        "storekeeper late 60", "countedOn date", "aisle int 1-90"], [
        "active blocked discontinued; Restrict=block active>blocked/unblock blocked>active;"
        " discontinue active,blocked>discontinued",
        "listed frozen delisted; freeze listed>frozen; thaw frozen>listed; delist listed>delisted",
        "active obsolete; Phase=phase-out active>obsolete/reinstate obsolete>active"]),
    "order": ("Place", ["reference code! 4-16", "subject text 100"], [
        "orderedOn~neededOn period", "totalCents cents 1-", "priority one low|normal|high|urgent", "pieces int 1-10000",
        "deliveryAddress text 160", "requestedBy text 60", "costCenter text 20", "express flag", "handler late 60",
        "discountPercent int 0-80", "currency one PLN|EUR|USD|CZK", "promisedOn date", "freightCents cents 0-"], [
        "draft submitted approved rejected closed; submit draft>submitted; Decide=approve submitted>approved/"
        "reject submitted>rejected; close approved>closed",
        "open released done cancelled; release open>released; Finish=complete released>done/abandon released>cancelled;"
        " cancel open>cancelled",
        "new confirmed shipped delivered; confirm new>confirmed; ship confirmed>shipped; deliver shipped>delivered"]),
    "request": ("Raise", ["title text 100", "requester text 60"], [
        "department text 60", "amountCents cents 1-", "justification text 200", "neededOn date",
        "urgency one low|medium|high", "headcount int 1-200", "email mail", "confidential flag", "approver late 60",
        "budgetCode code 4-10", "hours int 1-2000", "channel one web|phone|desk"], [
        "open approved declined withdrawn; Decide=approve open>approved/decline open>declined; withdraw open>withdrawn",
        "received reviewing accepted refused; review received>reviewing; Settle=accept reviewing>accepted/"
        "refuse reviewing>refused",
        "waiting granted denied expired; Answer=grant waiting>granted/deny waiting>denied; expire granted>expired"]),
    "invoice": ("Draft", ["number code! 5-18", "title text 100"], [
        "netCents cents 1-", "taxCents cents 0-", "currency one PLN|EUR|USD|CZK", "issuedOn~dueOn period",
        "recipient text 80", "costCenter text 20", "electronic flag", "reminders int 0-9", "clerk late 60",
        "servicePeriod text 40", "email mail", "discountPercent int 0-50"], [
        "draft issued paid void; issue draft>issued; Settle=pay issued>paid/cancel issued>void; discard draft>void",
        "draft sent disputed settled; send draft>sent; HandleDispute=dispute sent>disputed/resolve disputed>sent;"
        " settle sent>settled",
        "prepared released closed; release prepared>released; close released>closed; recall released>prepared"]),
    "payment": ("Enter", ["title text 100", "beneficiary text 80"], [
        "amountCents cents 1-", "currency one PLN|EUR|USD|CZK", "executeOn date", "accountNumber code 8-34",
        "method one transfer|card|cash", "urgent flag", "feeCents cents 0-", "signatory late 60",
        "installments int 1-60", "email mail", "valueDate date"], [
        "pending settled returned; Conclude=settle pending>settled/return pending>returned; retry returned>pending",
        "planned approved executed failed; approve planned>approved; Process=execute approved>executed/"
        "fail approved>failed",
        "entered cleared reversed; clear entered>cleared; reverse cleared>reversed"]),
    "contract": ("Prepare", ["contractNumber code! 5-16", "title text 120"], [
        "validFrom~validUntil period", "valueCents cents 0-", "counterparty text 80", "noticeDays int 0-365",
        "autoRenew flag", "scope text 200", "category one frame|single|service", "owner late 60",
        "penaltyPercent int 0-100", "signedOn date", "jurisdiction text 40"], [
        "draft active suspended terminated; sign draft>active; Hold=suspend active>suspended/resume suspended>active;"
        " terminate active,suspended>terminated",
        "offered accepted declined; Answer=accept offered>accepted/decline offered>declined; renew declined>offered",
        "draft signed expired; sign draft>signed; expire signed>expired"]),
    "booking": ("Book", ["bookedFor text 60", "contactName text 60"], [
        "startsOn~endsOn period", "email mail", "phone text 20", "purpose text 120", "guests int 0-500",
        "priceCents cents 0-", "origin one web|phone|desk|partner", "recurring flag", "host late 60",
        "remindOn date"], [
        "held fulfilled released; Close=release held>released/fulfil held>fulfilled!",
        "held confirmed cancelled used; confirm held>confirmed; Finish=cancel confirmed>cancelled/use confirmed>used!",
        "requested granted dropped collected; grant requested>granted; Settle=drop granted>dropped/"
        "collect granted>collected!; refuse requested>dropped"]),
    "ticket": ("Open", ["title text 120", "caseNumber code! 5-14"], [
        "severity one minor|major|critical", "reportedBy text 60", "email mail", "occurredOn date",
        "estimatedCents cents 0-", "location text 80", "description text 400", "escalated flag", "assignee late 60",
        "downtimeMinutes int 0-100000", "affected int 0-5000", "respondBy date"], [
        "open investigating resolved closed; investigate open>investigating; resolve investigating>resolved;"
        " Verify=close resolved>closed/reopen resolved>open",
        "new triaged fixed rejected; Triage=accept new>triaged/reject new>rejected; fix triaged>fixed",
        "reported confirmed settled; confirm reported>confirmed; settle confirmed>settled"]),
    "plan": ("Plan", ["title text 100", "code code! 3-12"], [
        "startsOn~endsOn period", "budgetCents cents 0-", "coordinator late 60", "participants int 1-1000",
        "shift one early|late|night", "location text 80", "progressPercent int 0-100", "mandatory flag",
        "description text 300", "reviewOn date", "effortHours int 1-5000"], [
        "planned running finished cancelled; start planned>running; Conclude=finish running>finished/"
        "abort running>cancelled; cancel planned>cancelled",
        "draft published withdrawn; Announce=publish draft>published/withdraw published>withdrawn;"
        " revise withdrawn>draft",
        "scheduled active paused completed; begin scheduled>active; Interrupt=pause active>paused/continue paused>active;"
        " complete active>completed"]),
    "check": ("Schedule", ["subject text 100", "protocolNumber code! 4-14"], [
        "plannedOn date", "inspector late 60", "score int 0-100", "findings int 0-500", "category one safety|quality|legal",
        "costCents cents 0-", "external flag", "siteName text 80", "durationMinutes int 5-2880", "standard text 40",
        "repeatOn date"], [
        "scheduled passed failed; Conclude=pass scheduled>passed/fail scheduled>failed; repeat failed>scheduled",
        "open measured signed; measure open>measured; sign measured>signed",
        "planned ongoing accepted objected; start planned>ongoing; Judge=accept ongoing>accepted/object ongoing>objected"]),
    "limit": ("Propose", ["name text 80", "holderName text 80"], [
        "ceilingCents cents 1-", "validFrom~validUntil period", "warnPercent int 1-100", "scope one person|team|company",
        "currency one PLN|EUR|USD|CZK", "strict flag", "guardian late 60", "maxItems int 1-10000", "department text 60",
        "revisedOn date"], [
        "proposed active frozen; activate proposed>active; SwitchFreeze=freeze active>frozen/unfreeze frozen>active",
        "proposed approved revoked; approve proposed>approved; revoke approved>revoked"]),
    "rate": ("Define", ["name text 80", "code code! 2-10"], [
        "priceCents cents 1-", "currency one PLN|EUR|USD|CZK", "validFrom~validUntil period", "vatPercent int 0-27",
        "minimumUnits int 1-1000", "description text 200", "unit one hour|day|piece|month", "featured flag",
        "maintainer late 60", "sortOrder int 0-999", "region text 40", "level int 1-20"], [
        "draft published archived; publish draft>published; archive published>archived",
        "draft active retired; Switch=activate draft>active/deactivate active>draft; retire active>retired",
        "proposed effective replaced; Vote=adopt proposed>effective/drop proposed>replaced;"
        " replace effective>replaced"]),
    "document": ("File", ["documentNumber code! 4-18", "title text 120"], [
        "author text 60", "issuedOn date", "pages int 1-5000", "classification one public|internal|secret",
        "archiveBox text 20", "electronic flag", "reviewer late 60", "expiresOn date", "language one pl|en|de|uk",
        "copies int 1-500", "summary text 300", "retentionYears int 1-50"], [
        "draft reviewed final obsolete; review draft>reviewed; finalize reviewed>final; Revise=retire final>obsolete/"
        "restore obsolete>final",
        "received registered returned; TakeIn=accept received>registered/send-back received>returned",
        "filed borrowed destroyed; Circulate=lend filed>borrowed/take-back borrowed>filed; destroy filed>destroyed"]),
    "site": ("Set-Up", ["name text 80", "siteCode code! 3-10"], [
        "city text 40", "address text 160", "areaSquareMeters int 1-500000", "manager late 60", "phone text 20",
        "openedOn date", "rentCents cents 0-", "guarded flag", "zone one north|south|east|west", "docks int 0-200",
        "email mail", "leaseUntil date"], [
        "open closed; SwitchAccess=close open>closed/reopen closed>open",
        "planned operating suspended abandoned; launch planned>operating; Hold=suspend operating>suspended/"
        "resume suspended>operating; abandon suspended>abandoned"]),
    "account": ("Create", ["accountNumber code! 6-26", "holderName text 80"], [
        "currency one PLN|EUR|USD|CZK", "overdraftCents cents 0-", "openedOn date", "email mail", "statementDay int 1-28",
        "advisor late 60", "businessAccount flag", "interestBasisPoints int 0-3000", "purpose text 120",
        "tier one basic|plus|premium"], [
        "active locked closed; SwitchLock=lock active>locked/unlock locked>active; close active,locked>closed",
        "requested opened dormant; approve requested>opened; TrackActivity=mark-dormant opened>dormant/wake dormant>opened"]),
    "card": ("Order", ["cardNumber code! 8-19", "embossedName text 40"], [
        "expiresOn date", "dailyCents cents 0-", "contactless flag", "colour one white|blue|gold", "issuedTo text 60",
        "pinAttempts int 0-5", "custodian late 60", "department text 60", "monthlyUses int 0-1000"], [
        "ordered active blocked; activate ordered>active; Restrict=block active>blocked/unblock blocked>active",
        "ordered issued lost returned; hand-over ordered>issued; Close=report-lost issued>lost/"
        "take-back issued>returned"]),
    "notice": ("Write", ["subject text 120", "recipient text 80"], [
        "body text 600", "sendOn date", "channel one mail|letter|board", "level int 1-5", "email mail", "important flag",
        "signedBy late 60", "feeCents cents 0-", "language one pl|en|de|uk", "copies int 1-100", "answerBy date"], [
        "draft sent answered; send draft>sent; answer sent>answered",
        "draft queued delivered bounced; queue draft>queued; Deliver=confirm-delivery queued>delivered/"
        "bounce queued>bounced; correct bounced>draft",
        "written posted recalled; post written>posted; recall posted>recalled"]),
    "run": ("Prepare", ["name text 80", "runNumber code! 4-12"], [
        "periodStart~periodEnd period", "itemsPlanned int 1-100000", "totalCents cents 0-", "operatorName late 60",
        "mode one full|partial|trial", "automatic flag", "server text 40", "executeOn date", "warnings int 0-10000",
        "comment text 200"], [
        "prepared started finished failed; start prepared>started; Conclude=finish started>finished/fail started>failed;"
        " reset failed>prepared",
        "open calculated posted; calculate open>calculated; Settle=post calculated>posted/reopen calculated>open"]),
}

# Entity, archetype, >Parent. With * children draw on a number of the parent, like reservations on stock.
AREAS = """
Procurement: Vendor partner; PurchaseRequest request; PurchaseOrder order>Vendor; GoodsReceipt document>PurchaseOrder; VendorRating check>Vendor
Billing: BillingAccount account; Invoice invoice>BillingAccount; CreditNote invoice>Invoice; PaymentPlan plan>BillingAccount; DunningNotice notice>Invoice
Fleet: Vehicle asset; Driver person; Trip plan>Vehicle; FuelCard card>Driver; VehicleInspection check>Vehicle; ChargingPoint site
Payroll: PayrollRun run; SalaryBand rate; Payslip invoice>PayrollRun; BonusAward request; TaxDeclaration document>PayrollRun
Maintenance: Machine asset; WorkOrder order>Machine; SparePart stock; SparePartReservation booking>SparePart*; ServicePlan plan>Machine
RoomBooking: MeetingRoom asset; RoomReservation booking>MeetingRoom*; CateringOrder order>RoomReservation; RoomClosure plan>MeetingRoom; RoomEquipment stock
Claims: InsuranceClaim ticket; ClaimPayment payment>InsuranceClaim; LossAssessor person; DamageReport document>InsuranceClaim; RecoveryCase ticket>InsuranceClaim
Recruitment: JobOpening plan; JobCandidate person; JobApplication request>JobOpening; InterviewSlot booking>JobOpening*; JobOffer contract>JobCandidate
Training: Course rate; CourseSession plan>Course; SessionSeat booking>CourseSession*; Trainer person; CourseCertificate document>Course
Treasury: BankAccount account; OutgoingPayment payment>BankAccount; PaymentMandate contract>BankAccount; CashForecast plan; CurrencyRate rate
Shipping: Carrier partner; Shipment order>Carrier; Parcel document>Shipment; ShippingLabel stock; DeliveryAttempt check>Shipment
Returns: ReturnRequest request; ReturnParcel document>ReturnRequest; ReturnInspection check>ReturnRequest; RefundPayment payment>ReturnRequest; RestockingFee rate
Sales: SalesLead ticket; SalesQuote order>SalesLead; SalesOrder order>SalesQuote; SalesTerritory site; CommissionPayment payment>SalesOrder
Marketing: Campaign plan; Newsletter notice>Campaign; AdPlacement booking>Campaign*; Sponsorship contract; MarketingLeaflet stock
Support: SupportTicket ticket; SupportAgent person; EscalationNotice notice>SupportTicket; KnowledgeArticle document; ServiceLevel limit
CustomerAccounts: Customer partner; CustomerAddress site>Customer; LoyaltyCard card>Customer; CustomerCreditLimit limit>Customer; CustomerComplaint ticket>Customer
Production: ProductionLine asset; ProductionOrder order>ProductionLine; RawMaterial stock; MaterialReservation booking>RawMaterial*; LineStoppage ticket>ProductionLine
Quality: QualityAudit check; NonConformity ticket>QualityAudit; CorrectiveMeasure plan>NonConformity; TestProtocol document; MeasuringDevice asset
Safety: SafetyInspection check; WorkplaceAccident ticket; ProtectiveGear stock; GearReservation booking>ProtectiveGear*; EvacuationDrill plan; HazardNotice notice
Legal: LegalCase ticket; CourtHearing plan>LegalCase; PowerOfAttorney contract; LegalOpinion document>LegalCase; LawFirm partner
Compliance: ComplianceRule rate; ComplianceReview check>ComplianceRule; PolicyDocument document; ExceptionRequest request>ComplianceRule; ReportingDuty plan
Archive: ArchiveRoom site; ArchiveBox stock; ArchivedFile document>ArchiveRoom; FileLoan booking>ArchiveBox*; DisposalRun run>ArchiveRoom
RealEstate: Building site; BuildingLease contract>Building; Tenant partner; RentInvoice invoice>BuildingLease; RenovationProject plan>Building
Energy: PowerMeter asset; MeterReading check>PowerMeter; EnergyTariff rate; EnergyContract contract>EnergyTariff; ConsumptionLimit limit>PowerMeter
Waste: WasteContainer asset; WastePickup order>WasteContainer; WasteCarrier partner; WasteTransferNote document>WastePickup; DisposalFee rate
Travel: TravelRequest request; TravelBooking booking>TravelRequest; TravelAdvance payment>TravelRequest; TravelPolicy limit; HotelContract contract
Expenses: ExpenseReport invoice; ExpenseLine payment>ExpenseReport; ExpenseCategory rate; SpendingLimit limit>ExpenseCategory; ExpenseAudit check>ExpenseReport
Budgeting: AnnualBudget plan; BudgetLine limit>AnnualBudget; BudgetTransfer payment>BudgetLine; BudgetReview check>AnnualBudget; CostCenterOwner person
Accounting: LedgerAccount account; JournalEntry invoice>LedgerAccount; ClosingRun run; AccrualEntry payment>LedgerAccount; AuditTrailExport document>ClosingRun
Taxation: TaxReturn document; TaxPrepayment payment>TaxReturn; TaxOffice partner; TaxInspection check>TaxOffice; TaxRateChange rate
Leasing: LeasedAsset asset; LeaseAgreement contract>LeasedAsset; LeaseInstallment payment>LeaseAgreement; LeaseCompany partner; LeaseReturn check>LeaseAgreement
ItAssets: Laptop asset; LaptopLoan booking>Laptop; SoftwareLicense contract; LicenseSeat booking>SoftwareLicense*; DeviceRepair ticket>Laptop
AccessControl: AccessCard card; AccessZone site; AccessRequest request>AccessZone; AccessAudit check>AccessZone; VisitorPass card>AccessZone
Visitors: VisitorGroup partner; VisitAppointment booking>VisitorGroup; VisitorBadge stock; SiteTour plan; VisitorFeedback ticket>VisitAppointment
Parking: ParkingLot site; ParkingPermit card>ParkingLot; ParkingReservation booking>ParkingLot*; ParkingFine payment; ParkingTariff rate
Cafeteria: CafeteriaMenu rate; MealOrder order>CafeteriaMenu; PantryItem stock; PantryReservation booking>PantryItem*; HygieneCheck check; CafeteriaSupplier partner
EventPlanning: CompanyEvent plan; EventTicket booking>CompanyEvent*; EventSponsor partner; StageEquipment asset; EventInvoice invoice>CompanyEvent
Library: LibraryBook asset; BookLoan booking>LibraryBook; LibraryMember person; BookProposal request; OverdueNotice notice>BookLoan
Laboratory: LabSample document; LabTest check>LabSample; LabReagent stock; ReagentReservation booking>LabReagent*; LabInstrument asset
Research: ResearchProject plan; ResearchGrant contract>ResearchProject; FieldTrial check>ResearchProject; Patent document; ResearchPartner partner
ProductCatalog: ProductFamily rate; ProductVariant rate>ProductFamily; ProductPhoto document>ProductVariant; ProductRecall ticket>ProductVariant; ProductLaunch plan>ProductFamily
Pricing: PriceList rate; PriceChange request>PriceList; DiscountCampaign plan>PriceList; DiscountLimit limit; CompetitorPrice check
Warranty: WarrantyContract contract; WarrantyClaim ticket>WarrantyContract; ReplacementPart stock; ReplacementReservation booking>ReplacementPart*; WarrantyRepair order>WarrantyClaim
FieldService: ServiceTechnician person; ServiceVisit plan>ServiceTechnician; ServiceVan asset>ServiceTechnician; VisitReport document>ServiceVisit; ServiceArea site
Subscriptions: SubscriptionPlan rate; Subscription contract>SubscriptionPlan; SubscriptionInvoice invoice>Subscription; UsageQuota limit>Subscription; CancellationRequest request>Subscription
Telephony: PhoneNumber asset; PhoneContract contract>PhoneNumber; CallCenterShift plan; CallRecording document; RoamingLimit limit>PhoneContract
Networking: NetworkSite site; NetworkSwitch asset>NetworkSite; AddressPool stock; AddressReservation booking>AddressPool*; NetworkOutage ticket>NetworkSite
SoftwareDelivery: SoftwareProduct rate; SoftwareRelease run>SoftwareProduct; ChangeRequest request>SoftwareProduct; DefectReport ticket>SoftwareRelease; TestEnvironment asset
DataProtection: DataSubjectRequest request; ProcessingRecord document; DataBreach ticket; BreachNotification notice>DataBreach; PrivacyAssessment check>ProcessingRecord
BackupOperations: BackupPlan plan; BackupRun run>BackupPlan; TapeCartridge stock; TapeReservation booking>TapeCartridge*; RestoreRequest request>BackupRun
Communications: PressRelease notice; MediaContact person; PressConference plan; SeatInvitation booking>PressConference*; BrandAsset document
Franchising: FranchisePartner partner; FranchiseOutlet site>FranchisePartner; FranchiseAgreement contract>FranchisePartner; RoyaltyInvoice invoice>FranchiseAgreement; OutletInspection check>FranchiseOutlet
RetailStores: RetailStore site; StoreShift plan>RetailStore; CashRegister asset>RetailStore; ShelfItem stock; ShelfReservation booking>ShelfItem*; StoreDelivery order>RetailStore
GiftCards: GiftCardSeries rate; GiftCard card>GiftCardSeries; GiftCardTopUp payment>GiftCard; GiftCardDispute ticket>GiftCard; GiftCardAccount account
Construction: ConstructionSite site; ConstructionPhase plan>ConstructionSite; SubcontractorFirm partner; SiteDiary document>ConstructionSite; Scaffold asset; BuildingPermit contract>ConstructionSite
Tooling: ToolCrib site; HandTool stock; ToolReservation booking>HandTool*; ToolCalibration check; ToolPurchase order>ToolCrib
Chemicals: ChemicalProduct stock; ChemicalWithdrawal booking>ChemicalProduct*; SafetyDataSheet document>ChemicalProduct; ExposureLimit limit>ChemicalProduct; SpillReport ticket
Customs: CustomsDeclaration document; CustomsBroker partner; CustomsDuty payment>CustomsDeclaration; TariffCode rate; CustomsHold ticket>CustomsDeclaration
YardManagement: YardGate site; TruckArrival plan>YardGate; DockAppointment booking>YardGate*; TrailerCheck check>TruckArrival; YardMarshal person
Packaging: PackagingMaterial stock; PackagingReservation booking>PackagingMaterial*; PackagingDesign document; PackagingTest check>PackagingDesign; PackagingSupplier partner
Healthcare: MedicalExam check; CompanyDoctor person; VaccineStock stock; VaccinationSlot booking>VaccineStock*; SickNote document; HealthProgram plan
SocialFund: FundApplication request; FundPayment payment>FundApplication; HolidayVoucher card; FundRegulation document; FundCommittee plan
Mailroom: IncomingLetter document; CourierOrder order; PostageStamp stock; StampReservation booking>PostageStamp*; MailboxRental contract; MailroomClerk person
"""

# Numbers whose sum means nothing. A sum of drawn quantities would be the answer to card K1.
NO_SUM = {"quantity", "floor", "grade", "level", "score", "statementDay", "sortOrder", "aisle", "interestBasisPoints",
          "shelfLifeDays", "discountPercent", "warnPercent", "penaltyPercent", "progressPercent", "vatPercent", "pinAttempts"}
RESERVED_NAMES = {"id", "state", "text", "db", "tx", "cmd", "rows", "reader", "input", "request", "action", "value"}


class Dice:
    """Repeatable choices that do not depend on the Python version."""

    def __init__(self, key):
        self.key, self.count = key, 0

    def below(self, limit):
        self.count += 1
        digest = hashlib.sha256(f"{self.key}/{self.count}".encode()).digest()
        return int.from_bytes(digest[:8], "big") % limit

    def between(self, low, high):
        return low + self.below(high - low + 1)

    def pick(self, items):
        return items[self.below(len(items))]

    def chance(self, percent):
        return self.below(100) < percent

    def shuffled(self, items):
        pool = list(items)
        return [pool.pop(self.below(len(pool))) for _ in range(len(pool))]


def words(name):
    return re.findall(r"[A-Z][a-z0-9]*|^[a-z0-9]+", name)


def snake(name):
    return "_".join(words(name)).lower()


def slug(name):
    return "-".join(words(name)).lower()


def pascal(name):
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[-_ ]", name))


def camel(name):
    return name[:1].lower() + name[1:]


def phrase(name):
    return " ".join(words(name)).lower()


def plural(name):
    if name.endswith("y") and name[-2] not in "aeiou":
        return name[:-1] + "ies"
    return name + ("es" if name.endswith(("s", "x", "ch", "sh")) else "s")


def fill(prefix, items, suffix, indent=8, joint=", ", step=4):
    """Join items on one line, or break between them at the width of the code."""
    pad = " " * indent
    line = pad + prefix
    lines = []
    for position, item in enumerate(items):
        last = position == len(items) - 1
        piece = item + (suffix if last else joint.rstrip() if joint == ", " else "")
        lead = "" if position == 0 else " " if joint == ", " else joint
        if position and len(line + lead + piece) > WIDTH:
            lines.append(line)
            line = pad + " " * step + (lead.lstrip() if joint != ", " else "") + piece
        else:
            line += lead + piece
    if not items:
        line += suffix
    return lines + [line]


def wrapped(prefix, items, suffix):
    """Lines of SQL that keep to the width inside a statement of a method."""
    return [line[12:] for line in fill(prefix, items, suffix, 12)]


def select(columns, table, where="", order="", limit=0, group=""):
    clauses = [f"FROM {table}"]
    if where:
        clauses[0] += f" WHERE {where}"
    if group:
        clauses.append(f"GROUP BY {group}")
    if order:
        clauses.append(f"ORDER BY {order}" + (f" LIMIT {limit}" if limit else ""))
    head = f"SELECT {', '.join(columns)}"
    joined = " ".join([head, *clauses])
    if len(joined) <= 84:
        return [joined]
    return wrapped("SELECT ", list(columns), "") + clauses


def command(var, sql, args=(), tx=None, indent=8):
    """The statement that prepares SQL. Slices pass tx or null first, layers pass nothing."""
    pad = " " * indent
    extras = ([tx] if tx == "tx" or (tx and args) else []) + list(args)
    head = f"{pad}using var {var} = db.Sql("
    if len(sql) == 1:
        text = f'{head}"{sql[0]}"' + "".join(f", {extra}" for extra in extras) + ");"
        if len(text) <= WIDTH:
            return [text]
        first, second = f'{head}"{sql[0]}",', f"{pad}    {', '.join(extras)});"
        if extras and len(first) <= WIDTH and len(second) <= WIDTH:
            return [first, second]
    return [f'{head}"""', *(f"{pad}    {line}" for line in sql),
            *fill('"""' + (", " if extras else ""), extras, ");", indent + 4)]


def bind(name, value):
    return f'("${name}", {value})'


def quoted(values):
    return " or ".join(f'"{value}"' for value in values)


def among(states):
    if len(states) == 1:
        return f"state = '{states[0]}'"
    listed = ", ".join(f"'{state}'" for state in states)
    return f"state IN ({listed})"


class Field:
    TYPES = {"text": "string", "code": "string", "mail": "string", "one": "string", "late": "string?",
             "int": "int", "cents": "long", "date": "DateOnly", "flag": "bool"}
    READERS = {"text": "GetString", "code": "GetString", "mail": "GetString", "one": "GetString", "int": "GetInt32",
               "cents": "GetInt64", "date": "GetFieldValue<DateOnly>", "flag": "GetBoolean"}

    def __init__(self, name, kind, limits="", dice=None, after=None):
        self.name, self.unique, self.after = name, kind.endswith("!"), after
        self.kind = kind.rstrip("!")
        self.low = self.high = None
        self.values = ()
        if self.kind in ("text", "late"):
            self.high = int(limits) + (dice.pick((0, 0, 20, 40, -5)) if dice else 0)
        elif self.kind == "one":
            values = limits.split("|")
            self.values = tuple(values if dice is None or dice.chance(60) or len(values) < 4 else values[:-1])
        elif self.kind in ("code", "int", "cents"):
            low, _, high = limits.partition("-")
            self.low, self.high = int(low), int(high) if high else None
            if dice and self.high and self.kind != "code" and self.high not in (100, 28, 27):
                self.high *= dice.pick((1, 1, 2, 3))
            elif dice and self.kind == "code":
                self.high += dice.pick((0, 0, 2, 4))
        self.prop, self.column, self.slug = pascal(name), snake(name), slug(name)

    @property
    def number(self):
        return self.kind in ("int", "cents")

    @property
    def type(self):
        return self.TYPES[self.kind]

    @property
    def declared(self):
        sql = {"int": "INTEGER", "cents": "INTEGER", "flag": "INTEGER"}.get(self.kind, "TEXT")
        return f"{self.column} {sql}" + ("" if self.kind == "late" else " NOT NULL")

    def read(self, index):
        if self.kind == "late":
            return f"reader.IsDBNull({index}) ? null : reader.GetString({index})"
        return f"reader.{self.READERS[self.kind]}({index})"

    def input(self):
        kind = self.type if self.kind in ("int", "cents", "date", "flag") else "string?"
        strict = "[property: JsonNumberHandling(JsonNumberHandling.Strict)] " if self.number else ""
        return f"{strict}{kind} {self.prop}"

    def checks(self):
        name = self.name
        if self.kind in ("text", "late"):
            return [f"string.IsNullOrWhiteSpace({name})", f"{name}.Length > {self.high}"]
        if self.kind == "code":
            return [f"string.IsNullOrWhiteSpace({name})", f"{name}.Length < {self.low}", f"{name}.Length > {self.high}"]
        if self.kind == "mail":
            return [f"string.IsNullOrWhiteSpace({name})", f"!{name}.Contains('@')"]
        if self.kind == "one":
            return [f"{name} is not ({quoted(self.values)})"]
        if self.kind == "date":
            return [f"{name} < {self.after}"] if self.after else [f"{name}.Year < 2000"]
        if self.number:
            low = f"{name} <= 0" if self.low == 1 else f"{name} < {self.low}"
            return [low] + ([f"{name} > {self.high}"] if self.high else [])
        return []

    def good(self, n):
        if self.kind == "code":
            size = max(self.low, min(self.high, 6))
            return f"{'KX' if size > 4 else ''}{n:0{size - (2 if size > 4 else 0)}d}"
        if self.kind == "one":
            return self.values[n % len(self.values)]
        if self.kind == "mail":
            return f"office{n}@example.com"
        if self.kind == "date":
            return f"2026-{(9 if self.after else 1) + n % 3:02d}-{n % 27 + 1:02d}"
        if self.kind == "flag":
            return n % 2 == 1
        if self.number:
            if self.name in ("units", "capacity"):
                return min(self.high or 5000, 5000)
            return self.low + n % (min(self.high, 900) - self.low + 1) if self.high else self.low + 1000 + n * 7
        return f"{' '.join(words(self.prop))} {n}"[:self.high]

    def bad(self):
        if self.kind in ("text", "late"):
            return ["  ", "x" * (self.high + 1), None]
        if self.kind == "code":
            return ["", "7" * (self.high + 1), "7" * (self.low - 1)]
        if self.kind == "mail":
            return ["nobody", None]
        if self.kind == "one":
            return ["other", None]
        if self.kind == "date":
            return ["1999-01-01", "soon"]
        if self.number:
            return [self.low - 1, str(self.low), 1.5] + ([self.high + 1] if self.high else [])
        return ["yes"]


class Move:
    def __init__(self, text):
        verb, _, path = text.strip().partition(" ")
        sources, _, target = path.partition(">")
        self.verb, self.draws = verb, target.endswith("!")
        self.sources, self.target = tuple(sources.split(",")), target.rstrip("!")
        self.name = pascal(verb)


class Operation:
    """One feature: a slice, or the lines that the same routes need in every layer."""

    def __init__(self, entity, feature, routes, members, repository, record, body, probes=(), kind=""):
        self.entity, self.feature, self.routes, self.members = entity, feature, routes, members
        self.repository, self.record, self.body = repository, record, body
        self.probes, self.kind, self.text = list(probes), kind, None

    def endpoints(self):
        return [line for verb, path, params, method, args, _ in self.routes for line in
                mapping(verb, path, params, f"{self.entity.service}.{method}({args}).Http()")]

    def slice(self):
        if self.text:
            return self.text
        name = self.feature
        maps = [line for verb, path, params, _, _, args in self.routes for line in
                mapping(verb, path, params, f"{name}Handler.Execute(new {name}({args})).Http()")]
        return lines(f"public sealed record {name}({self.record});", "", f"internal static class {name}Handler", "{",
                     f"    public static Reply Execute({name} request)", "    {", *self.body, "    }", "",
                     "    public static void Map(WebApplication app)", "    {", *maps, "    }", "}")


def lines(*parts):
    return "\n".join(parts) + "\n"


def mapping(verb, path, params, call):
    text = f'        app.Map{verb}("{path}", ({params}) => {call});'
    if len(text) <= WIDTH + 4:
        return [text]
    return [f'        app.Map{verb}("{path}", ({params}) =>', f"            {call});"]


def member(signature, body):
    return "\n".join([f"    {signature}", "    {", *body, "    }"])


def interleave(base, additions, dice):
    """Keep the first operations in their order and put each later one somewhere around them."""
    result = list(base)
    for addition in additions:
        result.insert(dice.between(0, len(result)), addition)
    return result


class Entity:
    drawn = None
    children = ()

    def __init__(self, area, name, kind, parent=None, draws=False):
        self.area, self.name, self.kind, self.parent, self.draws = area, name, kind, parent, draws
        self.var, self.many = camel(name), plural(name)
        self.table, self.log = snake(self.many), f"{snake(name)}_history"
        self.key = f"{snake(name)}_id"
        self.route = f"/{slug(area.name)}/{slug(self.many)}"
        self.repo, self.service = f"{name}Repository", f"{name}Service"
        self.methods, self.contracts, self.operations = {}, {}, []
        self.children, self.guards = [], {}
        self.base_methods = []

    def prepare(self):
        dice = Dice(f"{self.area.name}/{self.name}/fields")
        self.verb, leads, pool, machines = ARCHETYPES[self.kind]
        self.verb = pascal(self.verb)
        taken = RESERVED_NAMES | {self.var} | ({self.parent.var, f"{self.parent.var}Id"} if self.parent else set())
        self.fields = []
        want = dice.between(3, 8)

        def add(text):
            name, kind, limits = (text + " ").split(" ", 2)
            names = name.split("~")
            if taken & set(names) or any(f.kind == kind and kind in ("code", "code!", "late") for f in self.fields):
                return
            if kind.startswith("code") and any(f.kind == "code" for f in self.fields):
                return
            if kind == "period":
                self.fields += [Field(names[0], "date"), Field(names[1], "date", after=names[0])]
            else:
                self.fields.append(Field(name, kind, limits.strip(), dice))
            taken.update(names)

        add(dice.pick(leads) if self.name not in ("CreditNote",) else leads[0])
        if self.kind == "stock":
            add("units int 0-100000")
            self.drawn = self.fields[-1] if self.children and any(c.draws for c in self.children) else None
        elif any(child.draws for child in self.children):
            add("capacity int 1-10000")
            self.drawn = self.fields[-1]
        if self.draws:
            add("quantity int 1-")
        for text in dice.shuffled(pool):
            if len(self.fields) >= want:
                break
            add(text)
        self.lead = self.fields[0]
        self.late = next((f for f in self.fields if f.kind == "late"), None)
        self.unique = next((f for f in self.fields if f.unique), None)
        self.entered = [f for f in self.fields if f.kind != "late"]
        parts = [part.strip() for part in dice.pick(machines).split(";")]
        self.states = parts[0].split()
        self.groups = []
        for part in parts[1:]:
            group, _, moves = part.rpartition("=")
            self.groups.append((group, [Move(move) for move in moves.split("/")]))
        self.moves = [move for _, moves in self.groups for move in moves]
        self.final = [s for s in self.states if not any(s in move.sources for move in self.moves)]
        self.live = [s for s in self.states if s not in self.final]
        self.has_log = dice.chance(85)
        self.log_state = dice.chance(50)
        self.log_edits = dice.chance(50)
        self.frozen = [s for s in self.final or self.states[1:2] if s != self.states[0]]
        self.edit_only_first = dice.chance(25)
        shown = [f for f in self.entered[1:] if f.kind != "one" or len(self.entered) < 4]
        self.shown = [self.lead, *dice.shuffled(shown)[:dice.between(1, 3)]]
        self.shown = [f for f in self.fields if f in self.shown]
        self.maximum = dice.between(8, 30) if self.parent and not self.draws and dice.chance(35) else 0
        self.blocked = self.parent and dice.chance(75)
        self.style = dice.chance(50)
        self.dice = Dice(f"{self.area.name}/{self.name}/operations")

    @property
    def parent_blocked(self):
        """States of the parent in which it takes no new children."""
        return self.parent.final or self.parent.states[-1:] if self.blocked else []

    def columns(self, late=True):
        return ([self.parent.key] if self.parent else []) + [f.column for f in (self.fields if late else self.entered)]

    def repository(self, name, signature, body):
        self.methods.setdefault(name, member(f"public static {signature}", body))
        return name

    def contract(self, name, fields):
        self.contracts.setdefault(name, fields)
        return name

    # Shared pieces

    def summary(self):
        parts = ["long Id"] + ([f"long {self.parent.name}Id"] if self.parent else [])
        return self.contract(f"{self.name}Summary", parts + [f"{f.type} {f.prop}" for f in self.shown] + ["string State"])

    def summary_columns(self):
        return ["id"] + ([self.parent.key] if self.parent else []) + [f.column for f in self.shown] + ["state"]

    def summary_values(self):
        first = 2 if self.parent else 1
        return ["reader.GetInt64(0)"] + (["reader.GetInt64(1)"] if self.parent else []) + [
            f.read(first + i) for i, f in enumerate(self.shown)] + [f"reader.GetString({first + len(self.shown)})"]

    def read_rows(self, kind, values):
        return ["        using var reader = cmd.ExecuteReader();", f"        var rows = new List<{kind}>();",
                *fill("while (reader.Read()) rows.Add(new(", values, "));")]

    def list_service(self, method, call, signature=""):
        return member(f"public static Reply {method}({signature})", [
            "        using var db = new DbSession();", f"        return new Reply(200, {self.repo}.{call});"])

    def validation(self, fields):
        groups = [f.checks() for f in fields if f.checks()]
        if not groups:
            return []
        if self.style and len(groups) > 2:
            return [line for checks in groups for line in fill("if (", checks, ") return new Reply(400);", joint=" || ")]
        return fill("if (", [c for checks in groups for c in checks], ") return new Reply(400);", joint=" || ")

    def deconstruct(self, names, source):
        if len(names) == 1:
            return [f"        var {names[0]} = {source}.{pascal(names[0])};"]
        return fill("var (", names, f") = {source};")

    def record_history(self, action, state):
        """The layered call and the slice statements that add one history entry."""
        if not self.has_log:
            return [], []
        columns, values = [self.key, "action"], ["$id", f"'{action}'"]
        if self.log_state:
            columns.append("state")
            values.append("$state")
        layered = [f'        {self.repo}.AddHistory(db, id, "{action}"' + (f", {state[0]}" if self.log_state else "") + ");"]
        args = [bind("id", state[2])] + ([bind("state", state[1])] if self.log_state else [])
        sliced = command("log", [f"INSERT INTO {self.log}({', '.join(columns)}) VALUES ({', '.join(values)})"], args, "tx")
        self.add_history()
        return layered, [*sliced, "        log.ExecuteNonQuery();"]

    def add_history(self):
        columns = [self.key, "action"] + (["state"] if self.log_state else [])
        names = ["id", "action"] + (["state"] if self.log_state else [])
        sql = [f"INSERT INTO {self.log}({', '.join(columns)}) VALUES ({', '.join('$' + n for n in names)})"]
        return self.repository("AddHistory", "void AddHistory(DbSession db, long id, string action"
                               + (", string state)" if self.log_state else ")"),
                               [*command("cmd", sql, [bind(n, n) for n in names]), "        cmd.ExecuteNonQuery();"])

    def find(self):
        columns = self.columns() + ["state"]
        first = 1 if self.parent else 0
        values = ["id"] + (["reader.GetInt64(0)"] if self.parent else []) + [
            f.read(first + i) for i, f in enumerate(self.fields)] + [f"reader.GetString({len(columns) - 1})"]
        return self.repository("Find", f"{self.name}? Find(DbSession db, long id)", [
            *command("cmd", select(columns, self.table, "id = $id"), [bind("id", "id")]),
            "        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return null;",
            *fill(f"return new {self.name}(", values, ");")])

    def set_state(self):
        return self.repository("SetState", "void SetState(DbSession db, long id, string state)", [
            *command("cmd", [f"UPDATE {self.table} SET state = $state WHERE id = $id"],
                     [bind("state", "state"), bind("id", "id")]), "        cmd.ExecuteNonQuery();"])

    def add_number(self, field):
        name = f"Add{field.prop}"
        return self.repository(name, f"void {name}(DbSession db, long id, int change)", [
            *command("cmd", [f"UPDATE {self.table} SET {field.column} = {field.column} + $change WHERE id = $id"],
                     [bind("change", "change"), bind("id", "id")]), "        cmd.ExecuteNonQuery();"])

    def count_open(self):
        parent = self.parent
        name = f"CountOpenFor{parent.name}"
        return self.repository(name, f"long {name}(DbSession db, long {parent.var}Id)", [
            *command("cmd", self.count_open_sql(), [bind("parent", f"{parent.var}Id")]),
            "        return (long)cmd.ExecuteScalar()!;"])

    def count_open_sql(self):
        return select(["COUNT(*)"], self.table, f"{self.parent.key} = $parent AND {among(self.live)}")

    def availability(self):
        child = next(c for c in self.children if c.draws)
        name = f"{self.name}Availability"
        self.area.constants.setdefault(name, [
            f"SELECT {self.drawn.column} - COALESCE((SELECT SUM(quantity) FROM {child.table}",
            f"    WHERE {self.key} = $id AND {among(child.live)}),0)",
            f"FROM {self.table} WHERE id = $id"])
        self.repository("Available", "long? Available(DbSession db, long id)", [
            f'        using var cmd = db.Sql({self.area.name}Tables.{name}, ("$id", id));',
            "        return cmd.ExecuteScalar() as long?;"])
        return f"{self.area.name}Tables.{name}"

    def exists(self, var, expression, name="find"):
        """Slice statements that answer 404 for an unknown row."""
        return [*command(name, select(["1"], self.table, "id = $id"), [bind("id", expression)], "null"),
                f"        if ({name}.ExecuteScalar() is null) return new Reply(404);"]

    def current_state(self, expression="request.Id"):
        return [*command("find", select(["state"], self.table, "id = $id"), [bind("id", expression)], "tx"),
                "        if (find.ExecuteScalar() is not string state) return new Reply(404);"]

    def loaded(self):
        self.find()
        return [f"        var {self.var} = {self.repo}.Find(db, id);",
                f"        if ({self.var} is null) return new Reply(404);"]

    LAYER_WRITE = ["        using var db = new DbSession();", "        using var tx = db.BeginTransaction();"]
    SLICE_WRITE = ["        using var db = Storage.Open();", "        using var tx = db.BeginTransaction(deferred: false);"]
    COMMIT = ["        tx.Commit();", "        return new Reply(204);"]

    # Operations

    def create(self):
        name = f"{self.verb}{self.name}"
        entered, parent = self.entered, self.parent
        inputs = ([f"long {parent.name}Id"] if parent else []) + [f.input() for f in entered]
        if parent:
            inputs[0] = "[property: JsonNumberHandling(JsonNumberHandling.Strict)] " + inputs[0]
        self.contract(f"{self.name}Input", inputs)
        names = ([f"{parent.var}Id"] if parent else []) + [f.name for f in entered]
        layered, sliced, repo = [], [], []
        if parent:
            if self.draws:
                constant = parent.availability()
                layered += [f"        if ({parent.repo}.Available(db, {parent.var}Id) is not long available) return new Reply(404);",
                            "        if (available < quantity) return new Reply(409);"]
                sliced += [f'        using var check = db.Sql({constant}, tx, ("$id", {parent.var}Id));',
                           "        if (check.ExecuteScalar() is not long available) return new Reply(404);",
                           "        if (available < quantity) return new Reply(409);"]
            else:
                parent.find()
                blocked = self.parent_blocked
                if blocked:
                    layered += [f"        var {parent.var} = {parent.repo}.Find(db, {parent.var}Id);",
                                f"        if ({parent.var} is null) return new Reply(404);",
                                f"        if ({state_test(parent.var + '.State', blocked, True)}) return new Reply(409);"]
                    sliced += [*command("parent", select(["state"], parent.table, "id = $id"),
                                        [bind("id", f"{parent.var}Id")], "tx"),
                               "        if (parent.ExecuteScalar() is not string state) return new Reply(404);",
                               f"        if ({state_test('state', blocked, True)}) return new Reply(409);"]
                else:
                    layered.append(f"        if ({parent.repo}.Find(db, {parent.var}Id) is null) return new Reply(404);")
                    sliced += [*command("parent", select(["1"], parent.table, "id = $id"),
                                        [bind("id", f"{parent.var}Id")], "tx"),
                               "        if (parent.ExecuteScalar() is null) return new Reply(404);"]
        if self.maximum:
            self.count_open()
            layered.append(f"        if ({self.repo}.CountOpenFor{parent.name}(db, {parent.var}Id) >= {self.maximum})"
                           " return new Reply(409);")
            sliced += [*command("open", self.count_open_sql(), [bind("parent", f"{parent.var}Id")], "tx"),
                       f"        if ((long)open.ExecuteScalar()! >= {self.maximum}) return new Reply(409);"]
        if self.unique:
            layered += self.taken_layered()
            sliced += self.taken_slice()
        columns = self.columns(late=False)
        slots = [f"${c}" for c in columns]
        args = [bind(c, n) for c, n in zip(columns, names)]
        first = self.states[0]

        def insert(state):
            return [*wrapped(f"INSERT INTO {self.table}(", columns + ["state"], ")"),
                    *wrapped("VALUES (", slots + [state], ");"), "SELECT last_insert_rowid();"]

        self.repository("Add", "long Add(DbSession db, " + ", ".join(
            ([f"long {parent.var}Id"] if parent else []) + [f"{f.type} {f.name}" for f in entered]) + ", string state)", [
            *command("cmd", insert("$state"), args + [bind("state", "state")]),
            "        return (long)cmd.ExecuteScalar()!;"])
        self.methods["Add"] = rewrap(self.methods["Add"])
        log, slice_log = self.record_history(phrase(self.verb), (f'"{first}"', f'"{first}"', "id"))
        done = ["        tx.Commit();", "        return new Reply(201, new Created(id));"]
        checks = self.validation(entered)
        service = member(f"public static Reply {self.verb}({self.name}Input input)", [
            *self.deconstruct(names, "input"), *checks, *self.LAYER_WRITE, *layered,
            *fill(f"var id = {self.repo}.Add(", ["db", *names, f'"{first}"'], ");"), *log, *done])
        body = [*self.deconstruct(names, "request.Input"), *checks, *self.SLICE_WRITE, *sliced,
                *command("insert", insert(f"'{first}'"), args, "tx"), "        var id = (long)insert.ExecuteScalar()!;",
                *slice_log, *done]
        return Operation(self, name, [("Post", self.route, f"{self.name}Input input", self.verb, "input", "input")],
                         [service], [], f"{self.name}Input Input", body, kind="create")

    def taken_layered(self):
        field = self.unique
        name = f"{field.prop}Taken"
        self.repository(name, f"bool {name}(DbSession db, string {field.name})", [
            *command("cmd", select(["1"], self.table, f"{field.column} = ${field.column}"), [bind(field.column, field.name)]),
            "        return cmd.ExecuteScalar() is not null;"])
        return [f"        if ({self.repo}.{name}(db, {field.name})) return new Reply(409);"]

    def taken_slice(self):
        field = self.unique
        return [*command("taken", select(["1"], self.table, f"{field.column} = ${field.column}"),
                         [bind(field.column, field.name)], "tx"),
                "        if (taken.ExecuteScalar() is not null) return new Reply(409);"]

    def get(self):
        self.find()
        name = self.contract(f"{self.name}Details", ["long Id"] + ([f"long {self.parent.name}Id"] if self.parent else [])
                             + [f"{f.type} {f.prop}" for f in self.fields] + ["string State"])
        props = ["Id"] + ([f"{self.parent.name}Id"] if self.parent else []) + [f.prop for f in self.fields] + ["State"]
        columns = self.columns() + ["state"]
        first = 1 if self.parent else 0
        values = ["request.Id"] + (["reader.GetInt64(0)"] if self.parent else []) + [
            f.read(first + i) for i, f in enumerate(self.fields)] + [f"reader.GetString({len(columns) - 1})"]
        service = member("public static Reply Get(long id)", [
            "        using var db = new DbSession();", *self.loaded(),
            *fill(f"return new Reply(200, new {name}(", [f"{self.var}.{p}" for p in props], "));")])
        body = ["        using var db = Storage.Open();",
                *command("cmd", select(columns, self.table, "id = $id"), [bind("id", "request.Id")], "null"),
                "        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return new Reply(404);",
                *fill(f"return new Reply(200, new {name}(", values, "));")]
        return self.by_id("Get", f"Get{self.name}", "Get", "", service, body)

    def by_id(self, verb, feature, method, tail, service, body, contract=None, probes=None, kind=""):
        path = f"{self.route}/{{id:long}}{tail}"
        params, args, record, given = "long id", "id", "long Id", "id"
        if contract:
            params, args = f"long id, {contract} input", "id, input"
            record, given = f"long Id, {contract} Input", "id, input"
        if probes is None:
            probes = [("GET", f"{self.route}/<{self.name}>{tail}", None, 200),
                      ("GET", f"{self.route}/{UNKNOWN}{tail}", None, 404)]
        return Operation(self, feature, [(verb, path, params, method, args, given)], [service], [], record, body, probes,
                         kind or method)

    def reading(self, feature, method, tail, sql, params=(), checks=(), probes=(), single=False, order=None):
        """A list, or the first row of one. params: (C# type, name) taken from the path or query."""
        kind = self.summary()
        args = [bind(name, name) for _, name in params]
        signature = ", ".join(["DbSession db", *(f"{t.rstrip('?')} {n}" for t, n in params)])
        result = f"{kind}? " if single else f"List<{kind}> "
        self.repository(method, f"{result}{method}({signature})", [
            *command("cmd", sql, args), f"        return Read(cmd){'.FirstOrDefault()' if single else ''};"])
        passed = ", ".join(["db", *(n for _, n in params)])
        head = [f"        {line.format(prefix='')}" for line in checks]
        outer = ", ".join(f"{t} {n}" for t, n in params)
        if single:
            service = member(f"public static Reply {method}({outer})", [
                *head, "        using var db = new DbSession();",
                f"        return {self.repo}.{method}({passed}) is {kind} {self.var}",
                f"            ? new Reply(200, {self.var}) : new Reply(404);"])
        else:
            service = member(f"public static Reply {method}({outer})", [
                *head, "        using var db = new DbSession();",
                f"        return new Reply(200, {self.repo}.{method}({passed}));"])
        values = [bind(name, f"request.{pascal(name)}") for _, name in params]
        start = [f"        {line.format(prefix='request.')}" for line in checks]
        start = [re.sub(r"request\.(\w)", lambda m: "request." + m[1].upper(), line) for line in start]
        body = [*start, "        using var db = Storage.Open();", *command("cmd", sql, values, "null")]
        if single:
            body += ["        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return new Reply(404);",
                     *fill(f"return new Reply(200, new {kind}(", self.summary_values(), "));")]
        else:
            body += [*self.read_rows(kind, self.summary_values()), "        return new Reply(200, rows);"]
        given = ", ".join(n for _, n in params)
        return Operation(self, feature, [("Get", self.route + tail, outer, method, given, given)], [service], [],
                         ", ".join(f"{t} {pascal(n)}" for t, n in params), body, probes, method)

    def rows(self, where="", order="id", limit=0):
        return select(self.summary_columns(), self.table, where, order, limit)

    def list(self):
        order = self.dice.pick(("id", "id", "id DESC", f"{self.lead.column}, id"))
        return self.reading(f"List{self.many}", "List", "", self.rows(order=order), probes=[("GET", self.route, None, 200)])

    def list_by_state(self):
        order = self.dice.pick(("id", "id DESC", f"{self.shown[-1].column}, id"))
        return self.reading(f"List{self.many}ByState", "ListByState", "/states/{state}", self.rows("state = $state", order),
                            [("string", "state")], [f"if ({{prefix}}state is not ({quoted(self.states)})) return new Reply(400);"],
                            [("GET", f"{self.route}/states/{state}", None, 200) for state in self.states]
                            + [("GET", f"{self.route}/states/unheard", None, 400)])

    def search(self):
        texts = [f for f in self.fields if f.kind in ("text", "code", "mail", "late")]
        drawn = self.dice.shuffled(texts)[:self.dice.between(1, 2)]
        chosen = [f for f in texts if f in drawn]
        if self.dice.chance(50):
            where = " OR ".join(f"{f.column} LIKE '%' || $text || '%'" for f in chosen)
        else:
            where = " OR ".join(f"instr(lower({f.column}), lower($text)) > 0" for f in chosen)
        shortest = self.dice.pick((1, 2, 3))
        check = "if (string.IsNullOrWhiteSpace({prefix}text)" + (
            f" || {{prefix}}text.Length < {shortest}" if shortest > 1 else "") + ") return new Reply(400);"
        order = self.dice.pick((f"{chosen[0].column}, id", "id", "id DESC"))
        base = f"{self.route}/search"
        hit = (chosen[0].good(1) if chosen[0].kind != "late" else "Late")[:4].strip()
        return self.reading(f"Search{self.many}", "Search", "/search",
                            self.rows(where, order, self.dice.pick((20, 25, 50, 100))), [("string?", "text")], [check], [
                                ("GET", f"{base}?text={hit.replace(' ', '%20')}", None, 200),
                                ("GET", f"{base}?text=zzzzzz", None, 200), ("GET", f"{base}?text=%25_%25", None, 200),
                                ("GET", f"{base}?text=", None, 400), ("GET", base, None, 400)])

    def latest(self):
        return self.reading(f"GetLatest{self.name}", "FindLatest", "/latest", self.rows(order="id DESC", limit=1),
                            probes=[("GET", f"{self.route}/latest", None, 200)], single=True)

    def highest(self, field):
        method = f"FindHighest{field.prop}"
        return self.reading(f"Get{self.name}WithHighest{field.prop}", method, f"/highest-{field.slug}",
                            self.rows(order=f"{field.column} DESC, id", limit=1),
                            probes=[("GET", f"{self.route}/highest-{field.slug}", None, 200)], single=True)

    def by_code(self, field):
        method, tail = f"FindBy{field.prop}", f"/by-{field.slug}/{{{field.name}}}"
        sql = select(self.summary_columns(), self.table, f"{field.column} = ${field.name}")
        op = self.reading(f"Get{self.name}By{field.prop}", method, tail, sql, [("string", field.name)], single=True)
        op.probes = [("GET", f"{self.route}/by-{field.slug}/<{self.name}.{field.name}>", None, 200),
                     ("GET", f"{self.route}/by-{field.slug}/unheard", None, 404)]
        return op

    def before(self, field):
        live = self.dice.chance(50)
        where = f"{field.column} < $date" + (f" AND {among(self.live)}" if live else "")
        tail = f"/{field.slug}-before"
        return self.reading(f"List{self.many}{field.prop}Before", f"List{field.prop}Before", tail + "/{date}",
                            self.rows(where, f"{field.column}, id"), [("DateOnly", "date")], probes=[
                                ("GET", f"{self.route}{tail}/2026-10-15", None, 200),
                                ("GET", f"{self.route}{tail}/2020-01-01", None, 200),
                                ("GET", f"{self.route}{tail}/tomorrow", None, 400)])

    def at_least(self, field):
        kind = "int" if field.kind == "int" else "long"
        tail = f"/{field.slug}-from"
        return self.reading(f"List{self.many}From{field.prop}", f"List{field.prop}From", f"{tail}/{{minimum:{kind}}}",
                            self.rows(f"{field.column} >= $minimum", f"{field.column} DESC, id"), [(kind, "minimum")],
                            probes=[("GET", f"{self.route}{tail}/{field.low + 2}", None, 200),
                                    ("GET", f"{self.route}{tail}/2000000", None, 200),
                                    ("GET", f"{self.route}{tail}/many", None, 404)])

    def flagged(self, field):
        yes = self.dice.chance(70)
        name = field.prop if yes else f"Not{field.prop}"
        return self.reading(f"List{name}{self.many}", f"List{name}", f"/{slug(name)}",
                            self.rows(f"{field.column} = {int(yes)}", self.dice.pick(("id", "id DESC"))),
                            probes=[("GET", f"{self.route}/{slug(name)}", None, 200)])

    def by_choice(self, field):
        tail = f"/{field.slug}"
        return self.reading(f"List{self.many}By{field.prop}", f"ListBy{field.prop}", f"{tail}/{{{field.name}}}",
                            self.rows(f"{field.column} = ${field.name}", "id"), [("string", field.name)],
                            [f"if ({{prefix}}{field.name} is not ({quoted(field.values)})) return new Reply(400);"],
                            [("GET", f"{self.route}{tail}/{value}", None, 200) for value in field.values]
                            + [("GET", f"{self.route}{tail}/other", None, 400)])

    def scalar(self, feature, method, tail, sql, contract, params=(), checks=(), probes=(), parent=None):
        """One number about the entity, or about its rows below one parent."""
        self.repository(method, f"long {method}({', '.join(['DbSession db', *(f'{t} {n}' for t, n in params)])})", [
            *command("cmd", sql, [bind(n, n) for _, n in params]), "        return (long)cmd.ExecuteScalar()!;"])
        passed, outer = ", ".join(["db", *(n for _, n in params)]), ", ".join(f"{t} {n}" for t, n in params)
        head = [f"        {line.format(prefix='')}" for line in checks]
        start = [f"        {line.format(prefix='request.')}".replace("request.state", "request.State") for line in checks]
        opened, session = ["        using var db = Storage.Open();"], ["        using var db = new DbSession();"]
        if parent:
            parent.find()
            session.append(f"        if ({parent.repo}.Find(db, {parent.var}Id) is null) return new Reply(404);")
            opened += parent.exists("parent", f"request.{parent.name}Id", "parent")
        service = member(f"public static Reply {method}({outer})", [
            *head, *session, f"        return new Reply(200, new {contract}({self.repo}.{method}({passed})));"])
        body = [*start, *opened, *command("cmd", sql, [bind(n, f"request.{pascal(n)}") for _, n in params], "null"),
                f"        return new Reply(200, new {contract}((long)cmd.ExecuteScalar()!));"]
        given = ", ".join(n for _, n in params)
        route = tail if parent else self.route + tail
        return Operation(self, feature, [("Get", route, outer, method, given, given)], [service], [],
                         ", ".join(f"{t} {pascal(n)}" for t, n in params), body, probes, method)

    def count(self):
        live = self.dice.chance(30) and self.final
        name = "CountOpen" if live else "Count"
        tail = "/open-count" if live else "/count"
        sql = select(["COUNT(*)"], self.table, f"{among(self.live)}" if live else "")
        return self.scalar(f"{name}{self.many}", name, tail, sql, self.area.contract("Count", ["long Count"]),
                           probes=[("GET", self.route + tail, None, 200)])

    def count_by_state(self):
        return self.scalar(f"Count{self.many}ByState", "CountByState", "/states/{state}/count",
                           select(["COUNT(*)"], self.table, "state = $state"), self.area.contract("Count", ["long Count"]),
                           [("string", "state")], [f"if ({{prefix}}state is not ({quoted(self.states)})) return new Reply(400);"],
                           [("GET", f"{self.route}/states/{self.states[0]}/count", None, 200),
                            ("GET", f"{self.route}/states/unheard/count", None, 400)])

    def total(self, field):
        chosen = self.dice.pick((None, self.live, self.states[-1:]))
        sql = select([f"COALESCE(SUM({field.column}),0)"], self.table, f"{among(chosen)}" if chosen else "")
        return self.scalar(f"Sum{self.name}{field.prop}", f"Sum{field.prop}", f"/total-{field.slug}", sql,
                           self.area.contract("Sum", ["long Total"]),
                           probes=[("GET", f"{self.route}/total-{field.slug}", None, 200)])

    def below_parent(self):
        parent = self.parent
        return f"{parent.route}/{{{parent.var}Id:long}}/{slug(self.many)}", f"{parent.route}/<{parent.name}>/{slug(self.many)}", \
            f"{parent.route}/{UNKNOWN}/{slug(self.many)}"

    def list_for_parent(self):
        parent, (path, known, unknown) = self.parent, self.below_parent()
        order = self.dice.pick(("id", "id DESC", f"{self.shown[0].column}, id"))
        op = self.reading(f"List{self.many}For{parent.name}", f"ListFor{parent.name}", "",
                          self.rows(f"{parent.key} = ${parent.var}Id", order), [("long", f"{parent.var}Id")])
        parent.find()
        check = f"        if ({parent.repo}.Find(db, {parent.var}Id) is null) return new Reply(404);"
        opened = "        using var db = new DbSession();"
        op.members = [op.members[0].replace(opened, f"{opened}\n{check}")]
        op.body[1:1] = parent.exists("parent", f"request.{parent.name}Id", "parent")
        op.routes = [("Get", path, *op.routes[0][2:])]
        op.probes = [("GET", known, None, 200), ("GET", unknown, None, 404)]
        return op

    def count_for_parent(self):
        parent, (path, known, unknown) = self.parent, self.below_parent()
        return self.scalar(f"Count{self.many}For{parent.name}", f"CountFor{parent.name}", f"{path}/count",
                           select(["COUNT(*)"], self.table, f"{parent.key} = ${parent.var}Id"),
                           self.area.contract("Count", ["long Count"]), [("long", f"{parent.var}Id")], parent=parent,
                           probes=[("GET", f"{known}/count", None, 200), ("GET", f"{unknown}/count", None, 404)])

    def total_for_parent(self, field):
        parent, (path, known, unknown) = self.parent, self.below_parent()
        tail = f"/total-{field.slug}"
        return self.scalar(f"Sum{self.name}{field.prop}For{parent.name}", f"Sum{field.prop}For{parent.name}", path + tail,
                           select([f"COALESCE(SUM({field.column}),0)"], self.table, f"{parent.key} = ${parent.var}Id"),
                           self.area.contract("Sum", ["long Total"]), [("long", f"{parent.var}Id")], parent=parent,
                           probes=[("GET", known + tail, None, 200), ("GET", unknown + tail, None, 404)])

    def states_overview(self):
        kind = self.area.contract("StateCount", ["string State", "long Count"])
        sql = select(["state", "COUNT(*)"], self.table, group="state", order="state")
        rows = [*command("cmd", sql), *self.read_rows(kind, ["reader.GetString(0)", "reader.GetInt64(1)"])]
        self.repository("CountPerState", f"List<{kind}> CountPerState(DbSession db)", [*rows, "        return rows;"])
        return Operation(self, f"Count{self.many}PerState",
                         [("Get", f"{self.route}/states", "", "CountPerState", "", "")],
                         [self.list_service("CountPerState", "CountPerState(db)")], [], "",
                         ["        using var db = Storage.Open();", *rows, "        return new Reply(200, rows);"],
                         [("GET", f"{self.route}/states", None, 200)], "CountPerState")

    def history(self):
        kind = self.contract(f"{self.name}Event", ["long Seq", "string Action"] + (["string State"] if self.log_state else []))
        sql = select(["seq", "action"] + (["state"] if self.log_state else []), self.log, f"{self.key} = $id",
                     self.dice.pick(("seq", "seq", "seq DESC")))
        values = ["reader.GetInt64(0)", "reader.GetString(1)"] + (["reader.GetString(2)"] if self.log_state else [])
        rows = self.read_rows(kind, values)
        self.repository("ListHistory", f"List<{kind}> ListHistory(DbSession db, long id)", [
            *command("cmd", sql, [bind("id", "id")]), *rows, "        return rows;"])
        self.find()
        service = member("public static Reply ListHistory(long id)", [
            "        using var db = new DbSession();", f"        if ({self.repo}.Find(db, id) is null) return new Reply(404);",
            f"        return new Reply(200, {self.repo}.ListHistory(db, id));"])
        body = ["        using var db = Storage.Open();", *self.exists("find", "request.Id"),
                *command("cmd", sql, [bind("id", "request.Id")], "null"), *rows, "        return new Reply(200, rows);"]
        return self.by_id("Get", f"List{self.name}History", "ListHistory", "/history", service, body)

    def history_count(self):
        contract = self.area.contract("Count", ["long Count"])
        sql = select(["COUNT(*)"], self.log, f"{self.key} = $id")
        self.repository("CountHistory", "long CountHistory(DbSession db, long id)", [
            *command("cmd", sql, [bind("id", "id")]), "        return (long)cmd.ExecuteScalar()!;"])
        self.find()
        service = member("public static Reply CountHistory(long id)", [
            "        using var db = new DbSession();", f"        if ({self.repo}.Find(db, id) is null) return new Reply(404);",
            f"        return new Reply(200, new {contract}({self.repo}.CountHistory(db, id)));"])
        body = ["        using var db = Storage.Open();", *self.exists("find", "request.Id"),
                *command("cmd", sql, [bind("id", "request.Id")], "null"),
                f"        return new Reply(200, new {contract}((long)cmd.ExecuteScalar()!));"]
        return self.by_id("Get", f"Count{self.name}History", "CountHistory", "/history/count", service, body)

    def available(self):
        contract = self.contract(f"{self.name}Balance", ["long Id", "long Available"])
        constant = self.availability()
        service = member("public static Reply GetAvailable(long id)", [
            "        using var db = new DbSession();", f"        return {self.repo}.Available(db, id) is long available",
            f"            ? new Reply(200, new {contract}(id, available)) : new Reply(404);"])
        body = ["        using var db = Storage.Open();",
                f'        using var cmd = db.Sql({constant}, null, ("$id", request.Id));',
                "        return cmd.ExecuteScalar() is long available",
                f"            ? new Reply(200, new {contract}(request.Id, available)) : new Reply(404);"]
        return self.by_id("Get", f"Get{self.name}Balance", "GetAvailable", "/available", service, body)

    def editable(self):
        """Test on the state in which an edit is refused, for a given C# expression."""
        if self.edit_only_first:
            return lambda value: f'{value} != "{self.states[0]}"'
        return (lambda value: state_test(value, self.frozen, True)) if self.frozen else None

    def edit(self, fields):
        parts = "Period" if len(fields) > 1 else fields[0].prop
        verb = "Assign" if fields[0].kind == "late" else "Change"
        method, contract = f"{verb}{parts}", self.contract(f"{self.name}{parts}Input", [f.input() for f in fields])
        names = [f.name for f in fields]
        refused = self.editable()
        unique = fields[0].unique
        layered = [f"        if ({refused(self.var + '.State')}) return new Reply(409);"] if refused else []
        sliced = [f"        if ({refused('state')}) return new Reply(409);"] if refused else []
        if unique:
            layered += self.taken_layered()
            sliced += self.taken_slice()
        sql = [f"UPDATE {self.table} SET " + ", ".join(f"{f.column} = ${f.column}" for f in fields) + " WHERE id = $id"]
        args = [bind(f.column, f.name) for f in fields]
        types = ", ".join(f"{f.type.rstrip('?')} {f.name}" for f in fields)
        self.repository(f"Set{parts}", f"void Set{parts}(DbSession db, long id, {types})", [
            *command("cmd", sql, args + [bind("id", "id")]), "        cmd.ExecuteNonQuery();"])
        log, slice_log = self.record_history(f"{verb.lower()} {phrase(parts)}", (f"{self.var}.State", "state", "request.Id")) \
            if self.log_edits else ([], [])
        checks = self.validation(fields)
        found = self.current_state()
        if not refused and not (self.log_edits and self.has_log and self.log_state):
            found = self.exists("find", "request.Id")
            found = [line.replace("null, (", "tx, (") for line in found]
        load = self.loaded()
        if not any(f"{self.var}." in line for line in [*layered, *log]):
            load = [f"        if ({self.repo}.Find(db, id) is null) return new Reply(404);"]
        service = member(f"public static Reply {method}(long id, {contract} input)", [
            *self.deconstruct(names, "input"), *checks, *self.LAYER_WRITE, *load, *layered,
            f"        {self.repo}.Set{parts}(db, id, {', '.join(names)});", *log, *self.COMMIT])
        body = [*self.deconstruct(names, "request.Input"), *checks, *self.SLICE_WRITE, *found, *sliced,
                *command("update", sql, args + [bind("id", "request.Id")], "tx"), "        update.ExecuteNonQuery();",
                *slice_log, *self.COMMIT]
        tail = "/" + (slug(parts) if len(fields) == 1 else "period")
        path, given = f"{self.route}/<{self.name}>{tail}", {f.name: f.good(77) for f in fields}
        probes = [("PUT", path, given, 204), ("PUT", f"{self.route}/{UNKNOWN}{tail}", given, 404)]
        if unique:
            probes += [("PUT", path, given, 409)]
        probes += [("PUT", path, given | {f.name: bad}, 400) for f in fields for bad in f.bad()]
        if len(fields) > 1:
            probes.append(("PUT", path, dict(zip(names, reversed(given.values()))), 400))
        return self.by_id("Put", f"{verb}{self.name}{parts}", method, tail, service, body, contract, probes, kind="edit")

    def adjust(self):
        """Receive and issue units, a comparable pair in one feature."""
        field = next(f for f in self.fields if f.name == "units")
        contract = self.contract(f"{self.name}UnitsInput", [Field("units", "int", "1-").input()])
        blocked = self.frozen
        self.find()
        self.add_number(field)
        layered_check = [f'        if (action == "issue" && {self.var}.Units < units) return new Reply(409);']
        slice_check = [*command("stock", select(["units"], self.table, "id = $id"), [bind("id", "request.Id")], "tx"),
                       "        if (!request.Receive && (long)stock.ExecuteScalar()! < units) return new Reply(409);"]
        if self.drawn:
            constant = self.availability()
            layered_check = [f'        if (action == "issue" && {self.repo}.Available(db, id) < units) return new Reply(409);']
            slice_check = [f'        using var stock = db.Sql({constant}, tx, ("$id", request.Id));',
                           slice_check[-1]]
        log = [f"        {self.repo}.AddHistory(db, id, action" + (f", {self.var}.State" if self.log_state else "") + ");"] \
            if self.has_log else []
        slice_log = []
        if self.has_log:
            self.add_history()
            extra = (", state", ", $state") if self.log_state else ("", "")
            slice_log = [*command("log", [f"INSERT INTO {self.log}({self.key}, action{extra[0]}) VALUES ($id, $action{extra[1]})"],
                                  [bind("id", "request.Id"), bind("action", 'request.Receive ? "receive" : "issue"')]
                                  + ([bind("state", "state")] if self.log_state else []), "tx"),
                         "        log.ExecuteNonQuery();"]
        shared = member("private static Reply Adjust(long id, int units, string action)", [
            "        if (units <= 0) return new Reply(400);", *self.LAYER_WRITE, *self.loaded(),
            f"        if ({state_test(self.var + '.State', blocked, True)}) return new Reply(409);", *layered_check,
            f'        {self.repo}.AddUnits(db, id, action == "receive" ? units : -units);', *log, *self.COMMIT])
        body = ["        var units = request.Input.Units;", "        if (units <= 0) return new Reply(400);",
                *self.SLICE_WRITE, *self.current_state(),
                f"        if ({state_test('state', blocked, True)}) return new Reply(409);", *slice_check,
                *command("update", [f"UPDATE {self.table} SET units = units + $change WHERE id = $id"],
                         [bind("change", "request.Receive ? units : -units"), bind("id", "request.Id")], "tx"),
                "        update.ExecuteNonQuery();", *slice_log, *self.COMMIT]
        members = [f"    public static Reply {m}(long id, {contract} input) => Adjust(id, input.Units, \"{m.lower()}\");"
                   for m in ("Receive", "Issue")]
        params = f"long id, {contract} input"
        routes = [("Post", f"{self.route}/{{id:long}}/{m.lower()}", params, m, "id, input", f"id, input, {flag}")
                  for m, flag in (("Receive", "true"), ("Issue", "false"))]
        base = f"{self.route}/<{self.name}>"
        return Operation(self, f"Adjust{self.name}", routes, [*members, shared], [],
                         f"long Id, {contract} Input, bool Receive", body, [
                             ("POST", f"{base}/receive", {"units": 5}, 204), ("POST", f"{base}/issue", {"units": 3}, 204),
                             ("POST", f"{base}/issue", {"units": 100000000}, 409), ("POST", f"{base}/issue", {"units": 0}, 400),
                             ("POST", f"{base}/receive", {"units": "4"}, 400), ("POST", f"{base}/receive", {}, 400),
                             ("POST", f"{self.route}/{UNKNOWN}/issue", {"units": 1}, 404)], "adjust")

    def copy(self):
        columns, first = self.columns(late=False), self.states[0]
        log, slice_log = self.record_history("copy", (f'"{first}"', f'"{first}"', "copy"))
        log = [line.replace("(db, id,", "(db, copy,") for line in log]
        props = ([f"{self.parent.name}Id"] if self.parent else []) + [f.prop for f in self.entered]
        service = member("public static Reply Copy(long id)", [
            *self.LAYER_WRITE, *self.loaded(),
            *fill(f"var copy = {self.repo}.Add(", ["db", *(f"{self.var}.{p}" for p in props), f'"{first}"'], ");"), *log,
            "        tx.Commit();", "        return new Reply(201, new Created(copy));"])
        sql = [*wrapped(f"INSERT INTO {self.table}(", columns + ["state"], ")"),
               *wrapped("SELECT ", columns + [f"'{first}'"], ""), f"FROM {self.table} WHERE id = $id;",
               "SELECT last_insert_rowid();"]
        found = [line.replace("null, (", "tx, (") for line in self.exists("find", "request.Id")]
        body = [*self.SLICE_WRITE, *found, *command("insert", sql, [bind("id", "request.Id")], "tx"),
                "        var copy = (long)insert.ExecuteScalar()!;", *slice_log,
                "        tx.Commit();", "        return new Reply(201, new Created(copy));"]
        probes = [("POST", f"{self.route}/<{self.name}>/copies", None, 201), ("POST", f"{self.route}/{UNKNOWN}/copies", None, 404)]
        return self.by_id("Post", f"Copy{self.name}", "Copy", "/copies", service, body, probes=probes)

    def remove(self):
        first = self.states[0]
        sql = [f"DELETE FROM {self.table} WHERE id = $id"]
        if self.has_log:
            sql = [f"DELETE FROM {self.log} WHERE {self.key} = $id;", sql[0] + ";"]
        self.repository("Delete", "void Delete(DbSession db, long id)", [
            *command("cmd", sql, [bind("id", "id")]), "        cmd.ExecuteNonQuery();"])
        service = member("public static Reply Delete(long id)", [
            *self.LAYER_WRITE, *self.loaded(), f'        if ({self.var}.State != "{first}") return new Reply(409);',
            f"        {self.repo}.Delete(db, id);", *self.COMMIT])
        body = [*self.SLICE_WRITE, *self.current_state(), f'        if (state != "{first}") return new Reply(409);',
                *command("delete", sql, [bind("id", "request.Id")], "tx"), "        delete.ExecuteNonQuery();", *self.COMMIT]
        return self.by_id("Delete", f"Delete{self.name}", "Delete", "", service, body, probes=[], kind="delete")

    def move(self, group, moves):
        if len(moves) == 1:
            return self.single_move(moves[0])
        one, two = moves
        flag = one.name
        same = one.sources == two.sources and len(one.sources) == 1
        self.set_state()
        layered, sliced = [], []
        if same:
            layered = [f'        if ({self.var}.State != "{one.sources[0]}") return new Reply(409);',
                       f'        var state = action == "{one.verb}" ? "{one.target}" : "{two.target}";']
            sliced = [f'        if (state != "{one.sources[0]}") return new Reply(409);']
            target = f'request.{flag} ? "{one.target}" : "{two.target}"'
        else:
            choice = f'("{one.sources[0]}", "{one.target}") : ("{two.sources[0]}", "{two.target}")'
            layered = [f'        var (current, next) = action == "{one.verb}" ? {choice};',
                       f"        if ({self.var}.State != current) return new Reply(409);"]
            sliced = [f"        var (current, next) = request.{flag} ? {choice};",
                      "        if (state != current) return new Reply(409);"]
            target = "next"
        new = "state" if same else "next"
        drawing = [m for m in moves if m.draws and self.draws and self.parent.kind == "stock"]
        if drawing:
            m, units = drawing[0], self.parent.drawn
            self.parent.add_number(units)
            layered.append(f'        if (action == "{m.verb}")')
            layered.append(f"            {self.parent.repo}.Add{units.prop}(db, {self.var}.{self.parent.name}Id, -{self.var}.Quantity);")
            sliced += [f"        if ({'' if m is one else '!'}request.{flag})", "        {",
                       *command("withdraw", [
                           f"UPDATE {self.parent.table}",
                           f"SET {units.column} = {units.column} - (SELECT quantity FROM {self.table} WHERE id = $id)",
                           f"WHERE id = (SELECT {self.parent.key} FROM {self.table} WHERE id = $id)"],
                           [bind("id", "request.Id")], "tx", 12), "            withdraw.ExecuteNonQuery();", "        }"]
        guard, slice_guard = self.guarded(moves)
        log = []
        sql, args = [f"UPDATE {self.table} SET state = $state WHERE id = $id"], [bind("state", target), bind("id", "request.Id")]
        if self.has_log:
            self.add_history()
            log = [f"        {self.repo}.AddHistory(db, id, action" + (f", {new}" if self.log_state else "") + ");"]
            extra = (", state", ", $state") if self.log_state else ("", "")
            sql = [sql[0] + ";", f"INSERT INTO {self.log}({self.key}, action{extra[0]}) VALUES ($id, $action{extra[1]});"]
            args.insert(1, bind("action", f'request.{flag} ? "{one.verb}" : "{two.verb}"'))
        shared = member(f"private static Reply {group}(long id, string action)", [
            *self.LAYER_WRITE, *self.loaded(), *layered[:2], *guard, *layered[2:],
            f"        {self.repo}.SetState(db, id, {new});", *log, *self.COMMIT])
        body = [*self.SLICE_WRITE, *self.current_state(), *sliced[:len(sliced) if not drawing else (1 if same else 2)],
                *slice_guard, *(sliced[(1 if same else 2):] if drawing else []),
                *command("update", sql, args, "tx"), "        update.ExecuteNonQuery();", *self.COMMIT]
        members = [f'    public static Reply {m.name}(long id) => {group}(id, "{m.verb}");' for m in moves]
        routes = [("Post", f"{self.route}/{{id:long}}/{m.verb}", "long id", m.name, "id", f"id, {str(m is one).lower()}")
                  for m in moves]
        return Operation(self, f"{group}{self.name}", routes, [*members, shared], [], f"long Id, bool {flag}", body, kind="move")

    def guarded(self, moves):
        """Extra conditions of a state change: somebody is assigned, no open child is left."""
        layered, sliced = [], []
        for move in moves:
            rule = self.guards.get(move.verb)
            if rule == "late":
                layered.append(f"        if ({self.var}.{self.late.prop} is null) return new Reply(409);")
                sliced += [*command("unassigned", select(["1"], self.table, f"id = $id AND {self.late.column} IS NULL"),
                                    [bind("id", "request.Id")], "tx"),
                           "        if (unassigned.ExecuteScalar() is not null) return new Reply(409);"]
            elif rule:
                rule.count_open()
                layered.append(f"        if ({rule.repo}.CountOpenFor{self.name}(db, id) > 0) return new Reply(409);")
                sliced += [*command("open", rule.count_open_sql(), [bind("parent", "request.Id")], "tx"),
                           "        if ((long)open.ExecuteScalar()! > 0) return new Reply(409);"]
        return layered, sliced

    def single_move(self, move):
        self.set_state()
        guard, slice_guard = self.guarded([move])
        log = []
        sql, args = [f"UPDATE {self.table} SET state = '{move.target}' WHERE id = $id"], [bind("id", "request.Id")]
        if self.has_log:
            self.add_history()
            log = [f'        {self.repo}.AddHistory(db, id, "{move.verb}"' + (f', "{move.target}"' if self.log_state else "") + ");"]
            extra = (", state", f", '{move.target}'") if self.log_state else ("", "")
            sql = [sql[0] + ";", f"INSERT INTO {self.log}({self.key}, action{extra[0]}) VALUES ($id, '{move.verb}'{extra[1]});"]
        service = member(f"public static Reply {move.name}(long id)", [
            *self.LAYER_WRITE, *self.loaded(),
            f"        if ({state_test(self.var + '.State', move.sources, False)}) return new Reply(409);", *guard,
            f'        {self.repo}.SetState(db, id, "{move.target}");', *log, *self.COMMIT])
        body = [*self.SLICE_WRITE, *self.current_state(),
                f"        if ({state_test('state', move.sources, False)}) return new Reply(409);", *slice_guard,
                *command("update", sql, args, "tx"), "        update.ExecuteNonQuery();", *self.COMMIT]
        return self.by_id("Post", f"{move.name}{self.name}", move.name, f"/{move.verb}", service, body, probes=[], kind="move")

    def build(self):
        dice = self.dice
        base = [self.create, self.get]
        moves = [lambda group=group, moves=moves: self.move(group, moves) for group, moves in self.groups]
        single = [m for _, ms in self.groups if len(ms) == 1 for m in ms]
        if self.late and single and dice.chance(50):
            self.guards[dice.pick(single).verb] = "late"
        ending = [m for m in single if m.target in self.final and m.verb not in self.guards]
        followers = [c for c in self.children if not c.draws]
        if ending and followers and dice.chance(75):
            self.guards[ending[-1].verb] = dice.pick(followers)
        edits = []
        for f in self.fields:
            if f.after or f.name in ("units", "quantity"):
                continue
            pair = next((g for g in self.fields if g.after == f.name), None)
            edits.append([f, pair] if pair else [f])
        edits = dice.shuffled(edits)
        if "late" in self.guards.values():
            edits.sort(key=lambda fields: fields[0].kind != "late")
        change = [lambda fields=fields: self.edit(fields) for fields in edits]
        numbers = [f for f in self.fields if f.number and f.name not in NO_SUM]
        common = [self.list_by_state, self.search, self.count]
        if self.has_log:
            common.append(self.history)
        if numbers:
            common.append(lambda f=dice.pick(numbers): self.total(f))
        rare = [*change[1:], self.latest, self.states_overview, self.count_by_state]
        if self.has_log:
            rare.append(self.history_count)
        if self.unique:
            rare.append(lambda: self.by_code(self.unique))
        elif not self.draws:
            rare.append(self.copy)
        if not self.children:
            rare.append(self.remove)
        for f in self.fields:
            if f.kind == "date":
                rare.append(lambda f=f: self.before(f))
            elif f.kind == "flag":
                rare.append(lambda f=f: self.flagged(f))
            elif f.kind == "one":
                rare.append(lambda f=f: self.by_choice(f))
            elif f.number:
                rare += [lambda f=f: self.at_least(f), lambda f=f: self.highest(f)]
        if self.parent:
            common.append(self.list_for_parent)
            rare.append(self.count_for_parent)
            rare += [lambda f=f: self.total_for_parent(f) for f in numbers]
        target = dice.between(FEWEST, MOST)
        first = [builder() for builder in [*base, moves[0]]]
        self.base_methods = list(self.methods)
        later = [builder() for builder in [*moves[1:], self.list, *change[:1]]]
        if self.kind == "stock":
            later.append(self.adjust())
        if self.drawn:
            later.append(self.available())
        size = sum(len(op.routes) for op in first + later)
        skipped = []
        for builder in dice.shuffled(common):
            if size < target and dice.chance(90):
                later.append(builder())
                size += 1
            else:
                skipped.append(builder)
        for builder in dice.shuffled(rare) + skipped:
            if size >= target:
                break
            later.append(builder())
            size += 1
        self.operations = interleave(first, dice.shuffled(later), dice)

    # Files

    def model(self):
        fields = ["long Id"] + ([f"long {self.parent.name}Id"] if self.parent else []) + [
            f"{f.type} {f.prop}" for f in self.fields] + ["string State"]
        return lines(*record("internal", self.name, fields))

    def service_file(self):
        members = [text for op in self.operations for text in op.members]
        return lines(f"internal static class {self.service}", "{", "\n\n".join(members), "}")

    def repository_file(self):
        dice = Dice(f"{self.area.name}/{self.name}/repository")
        base = [self.methods[name] for name in self.base_methods]
        later = [text for name, text in self.methods.items() if name not in self.base_methods]
        members = interleave(base, later, dice)
        head = []
        if any("Read(cmd)" in text for text in members):
            head = ["using Microsoft.Data.Sqlite;", ""]
            members.append(member(f"private static List<{self.name}Summary> Read(SqliteCommand cmd)", [
                *self.read_rows(f"{self.name}Summary", self.summary_values()), "        return rows;"]))
        return lines(*head, f"internal static class {self.repo}", "{", "\n\n".join(members), "}")

    def tables(self):
        columns = ["id INTEGER PRIMARY KEY"] + ([f"{self.parent.key} INTEGER NOT NULL"] if self.parent else []) + [
            f.declared for f in self.fields] + ["state TEXT NOT NULL"]
        result = fill(f"CREATE TABLE IF NOT EXISTS {self.table}(", columns, ");", 12)
        if self.has_log:
            columns = ["seq INTEGER PRIMARY KEY", f"{self.key} INTEGER NOT NULL", "action TEXT NOT NULL"]
            result += fill(f"CREATE TABLE IF NOT EXISTS {self.log}(", columns + (["state TEXT NOT NULL"] if self.log_state else []),
                           ");", 12)
        return result

    # Requests

    def example(self, n):
        body = {f"{self.parent.var}Id": f"<{self.parent.name}>"} if self.parent else {}
        return body | {f.name: f.good(n) for f in self.entered}

    def fresh(self, parent=True):
        steps = self.parent.fresh() if self.parent and parent else []
        self.serial = getattr(self, "serial", 0) + 1
        return steps + [Step("POST", self.route, self.example(self.serial), 201, self.name)]

    def path_to(self, state):
        waiting, seen = deque([(self.states[0], [])]), {self.states[0]}
        while waiting:
            current, path = waiting.popleft()
            if current == state:
                return path
            for move in self.moves:
                if current in move.sources and move.target not in seen:
                    seen.add(move.target)
                    waiting.append((move.target, [*path, move]))
        raise ValueError(f"{self.name}: no way to {state}")

    def perform(self, move, expect=204):
        return [Step("POST", f"{self.route}/<{self.name}>/{move.verb}", None, expect)]

    def reach(self, moves, parent=True, late=True):
        """Create a row and take it through the moves. A guard may ask for the late text first."""
        steps = self.fresh(parent)
        if late and "late" in self.guards.values():
            steps.append(Step("PUT", f"{self.route}/<{self.name}>/{self.late.slug}", {self.late.name: "Late Person"}, 204))
        return steps + [step for move in moves for step in self.perform(move)]

    def script(self):
        reads = [probe for op in self.operations for probe in op.probes if op.routes[0][0] == "Get"]
        steps = [Step(m, p, b, None) for m, p, b, _ in reads if "<" not in p]
        for _ in range(3):
            steps += self.fresh()
        good = self.example(self.serial + 1)
        for f in self.entered:
            steps += [Step("POST", self.route, good | {f.name: bad}, 400) for bad in f.bad()]
        steps += [Step("POST", self.route, None, None), Step("POST", self.route, {}, 400)]
        if self.parent:
            steps.append(Step("POST", self.route, good | {f"{self.parent.var}Id": UNKNOWN}, 404))
        if self.unique:
            steps.append(Step("POST", self.route, good | {self.unique.name: f"<{self.name}.{self.unique.name}>"}, 409))
        if self.draws:
            steps.append(Step("POST", self.route, good | {"quantity": 20000000}, 409))
        for op in self.operations:
            if op.kind != "move":
                steps += [Step(*probe) for probe in op.probes]
        for move in self.moves:
            for source in move.sources:
                if self.guards.get(move.verb) == "late":
                    steps += [*self.reach(self.path_to(source), late=False), *self.perform(move, 409)]
                steps += self.reach([*self.path_to(source), move])
                steps += self.perform(move, None)
                steps += [Step(*probe[:3], None) for op in self.operations for probe in op.probes[:1]
                          if op.kind in ("edit", "adjust", "delete", "ListHistory", "CountHistory", "GetAvailable")]
                steps.append(Step("GET", f"{self.route}/<{self.name}>", None, 200))
            steps.append(Step("POST", f"{self.route}/{UNKNOWN}/{move.verb}", None, 404))
        if self.parent:
            steps += self.parent_steps()
        if any(op.kind == "delete" for op in self.operations):
            path = f"{self.route}/<{self.name}>"
            steps += [*self.fresh(), Step("DELETE", path, None, 204), Step("GET", path, None, 404),
                      Step("DELETE", path, None, 404), *self.reach(self.path_to(self.moves[0].target)), Step("DELETE", path, None, 409)]
        return steps + [Step(m, p, b, None) for m, p, b, _ in reads if "delete" not in p]

    def parent_steps(self):
        parent, steps = self.parent, []
        for verb, rule in parent.guards.items():
            if rule is self:
                move = next(m for m in parent.moves if m.verb == verb)
                steps += [*parent.reach(parent.path_to(move.sources[0])), *self.fresh(parent=False), *parent.perform(move, 409)]
        if self.parent_blocked:
            steps += parent.reach(parent.path_to(self.parent_blocked[0]))
            self.serial += 1
            steps.append(Step("POST", self.route, self.example(self.serial), None if self.draws else 409))
        if self.maximum:
            steps += parent.fresh()
            for _ in range(self.maximum):
                steps += self.fresh(parent=False)
            self.serial += 1
            steps.append(Step("POST", self.route, self.example(self.serial), 409))
        return steps


def state_test(value, states, inside):
    if len(states) == 1:
        return f'{value} {"==" if inside else "!="} "{states[0]}"'
    return f"{value} is {quoted(states)}" if inside else f"{value} is not ({quoted(states)})"


def rewrap(text):
    """Break a long signature between its parameters."""
    first, _, rest = text.partition("\n")
    if len(first) <= WIDTH:
        return text
    head, _, params = first.strip().partition("(")
    return "\n".join(fill(head + "(", params.rstrip(")").split(", "), ")", 4)) + "\n" + rest


def record(access, name, fields):
    text = f"{access} sealed record {name}({', '.join(fields)});"
    if len(text) <= WIDTH and "[property" not in text:
        return [text]
    if "[property" in text:
        return [f"{access} sealed record {name}("] + [
            f"    {field}{',' if i < len(fields) - 1 else ');'}" for i, field in enumerate(fields)]
    return fill(f"{access} sealed record {name}(", fields, ");", 0)


class Step:
    """One request. <Vehicle> stands for the id of the vehicle created last."""

    def __init__(self, method, path, body=None, expect=None, save=None):
        self.method, self.path, self.body, self.expect, self.save = method, path, body, expect, save

    def data(self):
        return {"method": self.method, "path": self.path, "body": self.body, "expect": self.expect, "save": self.save}


class Area:
    def __init__(self, text, change=None):
        """change gets the area after its entities know their fields and rules and before any code is made of them."""
        self.name, _, entities = text.partition(": ")
        self.entities, self.constants, self.shared = [], {}, {}
        known = {}
        for part in entities.split("; "):
            name, kind = part.split(" ")
            kind, _, parent = kind.partition(">")
            entity = Entity(self, name, kind, known[parent.rstrip("*")] if parent else None, parent.endswith("*"))
            if parent:
                entity.parent.children.append(entity)
            known[name] = entity
            self.entities.append(entity)
        for entity in self.entities:
            entity.prepare()
        if change:
            change(self)
        for entity in self.entities:
            entity.build()

    def contract(self, name, fields):
        self.shared.setdefault(f"{self.name}{name}", fields)
        return f"{self.name}{name}"

    def contracts(self):
        records = [item for entity in self.entities for item in entity.contracts.items()] + list(self.shared.items())
        body = [line for name, fields in records for line in record("public", name, fields)]
        head = ["using System.Text.Json.Serialization;", ""] if any("JsonNumberHandling" in line for line in body) else []
        return lines(*head, *body)

    def tables(self):
        return tables_file(self.name, [line for entity in self.entities for line in entity.tables()], self.constants)

    def operations(self):
        return [op for entity in self.entities for op in entity.operations]

    def script(self):
        return [step for entity in self.entities for step in entity.script()]

    def layered(self):
        endpoints = [line for op in self.operations() for line in op.endpoints()]
        files = {f"Endpoints/{self.name}.cs": map_class(self.name, endpoints)}
        for entity in self.entities:
            files[f"Models/{entity.name}.cs"] = entity.model()
            files[f"Services/{entity.service}.cs"] = entity.service_file()
            files[f"Data/{entity.repo}.cs"] = entity.repository_file()
        return files

    def slices(self):
        files = {f"Features/{self.name}/{op.feature}/{op.feature}Handler.cs": op.slice() for op in self.operations()}
        files[f"Features/{self.name}/{self.name}.cs"] = map_class(
            self.name, [f"        {op.feature}Handler.Map(app);" for op in self.operations()])
        return files


def map_class(name, body):
    return lines(f"internal static class {name}", "{", "    public static void Map(WebApplication app)", "    {", *body,
                 "    }", "}")


def tables_file(area, statements, constants):
    body = ["using Microsoft.Data.Sqlite;", "", f"internal static class {area}Tables", "{",
            "    internal static void Create(SqliteConnection db, SqliteTransaction tx)", "    {",
            '        using var command = db.Sql("""', *statements, '            """, tx);',
            "        command.ExecuteNonQuery();", "    }"]
    for name, sql in constants.items():
        body += ["", f'    internal const string {name} = """', *(f"        {line}" for line in sql), '        """;']
    return lines(*body, "}")


def small(design, path):
    return (SMALL / design / path).read_text(encoding="utf-8").replace("\r\n", "\n")


def small_members(path):
    """Header, members and closing line of a class of the small layered service."""
    head, _, rest = small("layered", path).partition("{\n")
    return head, rest.removesuffix("\n}\n").split("\n\n")


class Ledger:
    """One of the three inventory entities, which start from the text of the small services."""

    def __init__(self, name, row, values):
        self.name, self.repo, self.service = name, f"{name}Repository", f"{name}Service"
        self.row, self.values, self.operations, self.methods = row, values, [], {}

    def rows(self):
        return ["        using var reader = cmd.ExecuteReader();", f"        var rows = new List<{self.row}>();",
                *fill("while (reader.Read()) rows.Add(new(", self.values, "));")]

    def add(self, feature, routes, record, service, body, probes, kind=""):
        self.operations.append(Operation(self, feature, routes, service, [], record, body, probes, kind))

    def method(self, name, signature, body):
        self.methods.setdefault(name, member(f"public static {signature}", body))

    def reading(self, feature, method, path, sql, params=(), check="", probes=(), number="", single=False):
        """A list of rows, one row, or one number for the contract given by number."""
        outer = ", ".join(f"{t} {n}" for t, n in params)
        names = [n for _, n in params]
        kind = "long" if number else f"{self.row}?" if single else f"List<{self.row}>"
        closing = "return (long)cmd.ExecuteScalar()!;" if number else "return Read(cmd)" + (".FirstOrDefault();" if single else ";")
        taken = ", ".join(["DbSession db", *(t.rstrip("?") + " " + n for t, n in params)])
        self.method(method, f"{kind} {method}({taken})",
                    [*command("cmd", sql, [bind(n, n) for n in names]), f"        {closing}"])
        call = f"{self.repo}.{method}({', '.join(['db', *names])})"
        opened = "        using var db = new DbSession();"
        if single:
            answer = [f"        return {call} is {self.row} row", "            ? new Reply(200, row) : new Reply(404);"]
        else:
            answer = [f"        return new Reply(200, {f'new {number}({call})' if number else call});"]
        service = member(f"public static Reply {method}({outer})", [
            *([f"        if ({check}) return new Reply(400);"] if check else []), opened, *answer])
        inner = check
        for n in names:
            inner = re.sub(rf"\b{n}\b", f"request.{pascal(n)}", inner)
        body = [*([f"        if ({inner}) return new Reply(400);"] if check else []), "        using var db = Storage.Open();",
                *command("cmd", sql, [bind(n, f"request.{pascal(n)}") for n in names], "null")]
        if number:
            body.append(f"        return new Reply(200, new {number}((long)cmd.ExecuteScalar()!));")
        elif single:
            body += ["        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return new Reply(404);",
                     *fill(f"return new Reply(200, new {self.row}(", self.values, "));")]
        else:
            body += [*self.rows(), "        return new Reply(200, rows);"]
        self.add(feature, [("Get", path, outer, method, ", ".join(names), ", ".join(names))],
                 ", ".join(f"{t} {pascal(n)}" for t, n in params), [service], body, probes)


def gets(*paths):
    return [("GET", path, None, status) for path, status in paths]


WRITE, OPEN, COMMIT = Entity.LAYER_WRITE, Entity.SLICE_WRITE, Entity.COMMIT
RUN = "        cmd.ExecuteNonQuery();"


def stock_ledger():
    stock = Ledger("Stock", "StockLevel", ["reader.GetString(0)", "reader.GetInt64(1)"])
    sku, item = bind("sku", "sku"), bind("sku", "request.Sku")
    joined = "stock s JOIN stock_details d ON d.sku = s.sku"
    stock.method("Find", "StockItem? Find(DbSession db, string sku)", [
        *command("cmd", ["SELECT s.units, d.description, d.location, d.reorder_level, d.state", f"FROM {joined}",
                         "WHERE s.sku = $sku"], [sku]),
        "        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return null;",
        *fill("return new StockItem(", ["sku", "reader.GetInt64(0)", "reader.GetString(1)", "reader.GetString(2)",
                                        "reader.GetInt32(3)", "reader.GetString(4)"], ");")])
    stock.method("AddLog", "void AddLog(DbSession db, string sku, string action, int units)", [
        *command("cmd", ["INSERT INTO stock_log(sku, action, units) VALUES ($sku, $action, $units)"],
                 [sku, bind("action", "action"), bind("units", "units")]), RUN])
    log = "INSERT INTO stock_log(sku, action, units) VALUES ($sku, '{}', {})"
    find = [*command("find", ["SELECT state FROM stock_details WHERE sku = $sku"], [item], "tx"),
            "        if (find.ExecuteScalar() is not string state) return new Reply(404);"]
    load = ["        var item = StockRepository.Find(db, sku);", "        if (item is null) return new Reply(404);"]
    stock.reading("ListStock", "List", "/stock", ["SELECT sku, units FROM stock ORDER BY sku"], probes=gets(("/stock", 200)))

    checks = ["        var (sku, units, description, location, reorderLevel) = {};",
              "        if (string.IsNullOrWhiteSpace(sku) || units < 0 || reorderLevel < 0) return new Reply(400);",
              "        if (string.IsNullOrWhiteSpace(description) || string.IsNullOrWhiteSpace(location)) return new Reply(400);"]
    details = ["INSERT INTO stock_details(sku, description, location, reorder_level, state)",
               "VALUES ($sku, $description, $location, $level, 'open');"]
    given = [sku, bind("units", "units"), bind("description", "description"), bind("location", "location"),
             bind("level", "reorderLevel")]
    stock.method("Add", "void Add(DbSession db, string sku, int units, string description, string location, int reorderLevel)", [
        *command("cmd", ["INSERT INTO stock(sku, units) VALUES ($sku, $units);", *details], given), RUN])
    done = ["        tx.Commit();", "        return new Reply(201, new StockLevel(sku, units));"]
    new = {"sku": "K77", "units": 40, "description": "Hinge", "location": "Shelf 4", "reorderLevel": 50}
    stock.add("RegisterStock", [("Post", "/stock", "StockItemInput input", "Register", "input", "input")],
              "StockItemInput Input", [member("public static Reply Register(StockItemInput input)", [
                  checks[0].format("input"), *checks[1:], *WRITE,
                  "        if (StockRepository.Available(db, sku) is not null) return new Reply(409);",
                  "        StockRepository.Add(db, sku, units, description, location, reorderLevel);",
                  '        StockRepository.AddLog(db, sku, "register", units);', *done])], [
                  checks[0].format("request.Input"), *checks[1:], *OPEN,
                  *command("known", ["SELECT 1 FROM stock WHERE sku = $sku"], [sku], "tx"),
                  "        if (known.ExecuteScalar() is not null) return new Reply(409);",
                  *command("insert", ["INSERT INTO stock(sku, units) VALUES ($sku, $units);", *details,
                                      log.format("register", "$units") + ";"], given, "tx"),
                  "        insert.ExecuteNonQuery();", *done], [
                  ("POST", "/stock", new, 201), ("POST", "/stock", new, 409), ("POST", "/stock", new | {"units": -1}, 400),
                  ("POST", "/stock", new | {"sku": " "}, 400), ("POST", "/stock", new | {"location": None}, 400),
                  ("POST", "/stock", new | {"units": "3"}, 400)], "create")
    stock.add("GetStockDetails", [("Get", "/stock/{sku}/details", "string sku", "Details", "sku", "sku")], "string Sku", [
        member("public static Reply Details(string sku)", [
            "        using var db = new DbSession();", *load,
            *fill("return new Reply(200, new StockDetails(", ["item.Sku", "item.Units", "item.Description", "item.Location",
                                                             "item.ReorderLevel", "item.State"], "));")])], [
        "        using var db = Storage.Open();",
        *command("cmd", ["SELECT s.units, d.description, d.location, d.reorder_level, d.state", f"FROM {joined}",
                         "WHERE s.sku = $sku"], [item], "null"),
        "        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return new Reply(404);",
        *fill("return new Reply(200, new StockDetails(", [
            "request.Sku", "reader.GetInt64(0)", "reader.GetString(1)", "reader.GetString(2)", "reader.GetInt32(3)",
            "reader.GetString(4)"], "));")], gets(("/stock/A12/details", 200), ("/stock/a12/details", 404)))
    stock.reading("SumStockUnits", "SumUnits", "/inventory/total-units", ["SELECT COALESCE(SUM(units),0) FROM stock"],
                  number="InventorySum", probes=gets(("/inventory/total-units", 200)))
    stock.reading("SearchStock", "Search", "/inventory/stock-search", [
        "SELECT s.sku, s.units", f"FROM {joined}", "WHERE instr(lower(d.description), lower($text)) > 0",
        "ORDER BY s.sku LIMIT 50"], [("string?", "text")], "string.IsNullOrWhiteSpace(text)",
        gets(("/inventory/stock-search?text=part", 200), ("/inventory/stock-search", 400), ("/inventory/stock-search?text=", 400)))
    stock.reading("ListStockByState", "ListByState", "/inventory/stock-states/{state}", [
        "SELECT s.sku, s.units", f"FROM {joined}", "WHERE d.state = $state ORDER BY s.sku"], [("string", "state")],
        'state is not ("open" or "closed")', gets(("/inventory/stock-states/open", 200), ("/inventory/stock-states/closed", 200),
                                                  ("/inventory/stock-states/other", 400)))
    stock.reading("ListStockToReorder", "ListToReorder", "/inventory/stock-to-reorder", [
        "SELECT s.sku, s.units", f"FROM {joined}", "WHERE s.units < d.reorder_level ORDER BY s.units, s.sku"],
        probes=gets(("/inventory/stock-to-reorder", 200)))

    stock.method("Receive", "void Receive(DbSession db, string sku, int units)", [
        *command("cmd", ["UPDATE stock SET units = units + $units WHERE sku = $sku"], [bind("units", "units"), sku]), RUN])
    stock.add("ReceiveStock", [("Post", "/stock/{sku}/receipts", "string sku, StockReceiptInput input", "Receive", "sku, input",
                                "sku, input")], "string Sku, StockReceiptInput Input", [
        member("public static Reply Receive(string sku, StockReceiptInput input)", [
            "        var units = input.Units;", "        if (units <= 0) return new Reply(400);", *WRITE, *load,
            '        if (item.State != "open") return new Reply(409);', "        StockRepository.Receive(db, sku, units);",
            '        StockRepository.AddLog(db, sku, "receive", units);', *COMMIT])], [
        "        var units = request.Input.Units;", "        if (units <= 0) return new Reply(400);", *OPEN, *find,
        '        if (state != "open") return new Reply(409);',
        *command("update", ["UPDATE stock SET units = units + $units WHERE sku = $sku;", log.format("receive", "$units") + ";"],
                 [bind("units", "units"), item], "tx"), "        update.ExecuteNonQuery();", *COMMIT], [
        ("POST", "/stock/K77/receipts", {"units": 12}, 204), ("POST", "/stock/K77/receipts", {"units": 0}, 400),
        ("POST", "/stock/K77/receipts", {"units": "1"}, 400), ("POST", "/stock/none/receipts", {"units": 1}, 404)], "adjust")

    stock.method("SetState", "void SetState(DbSession db, string sku, string state)", [
        *command("cmd", ["UPDATE stock_details SET state = $state WHERE sku = $sku"], [bind("state", "state"), sku]), RUN])
    choice = '("open", "closed") : ("closed", "open")'
    stock.add("SwitchStock", [("Post", f"/stock/{{sku}}/{verb}", "string sku", pascal(verb), "sku", f"sku, {flag}")
                              for verb, flag in (("close", "true"), ("reopen", "false"))], "string Sku, bool Close", [
        '    public static Reply Close(string sku) => Switch(sku, "close");',
        '    public static Reply Reopen(string sku) => Switch(sku, "reopen");',
        member("private static Reply Switch(string sku, string action)", [
            *WRITE, *load, f'        var (current, next) = action == "close" ? {choice};',
            "        if (item.State != current) return new Reply(409);", "        StockRepository.SetState(db, sku, next);",
            "        StockRepository.AddLog(db, sku, action, 0);", *COMMIT])], [
        *OPEN, *find, f"        var (current, next) = request.Close ? {choice};",
        "        if (state != current) return new Reply(409);",
        *command("update", ["UPDATE stock_details SET state = $state WHERE sku = $sku;",
                            "INSERT INTO stock_log(sku, action, units) VALUES ($sku, $action, 0);"],
                 [bind("state", "next"), bind("action", 'request.Close ? "close" : "reopen"'), item], "tx"),
        "        update.ExecuteNonQuery();", *COMMIT], [
        ("POST", "/stock/K77/close", None, 204), ("POST", "/stock/K77/close", None, 409),
        ("POST", "/stock/K77/receipts", {"units": 12}, 409), ("POST", "/stock/K77/reopen", None, 204),
        ("POST", "/stock/none/reopen", None, 404)], "move")

    for prop, column, kind, check, good, bad in (
            ("Location", "location", "string", "string.IsNullOrWhiteSpace(location) || location.Length > 40", "Bay 9", " "),
            ("ReorderLevel", "reorder_level", "int", "reorderLevel < 0", 25, -1)):
        name, path = camel(prop), f"/stock/{{sku}}/{slug(prop)}"
        contract = f"Stock{prop}Input"
        update = [f"UPDATE stock_details SET {column} = ${column} WHERE sku = $sku"]
        stock.method(f"Set{prop}", f"void Set{prop}(DbSession db, string sku, {kind} {name})", [
            *command("cmd", update, [bind(column, name), sku]), RUN])
        known = [line.replace("SELECT state", "SELECT 1").replace("is not string state", "is null") for line in find]
        stock.add(f"ChangeStock{prop}", [("Put", path, f"string sku, {contract} input", f"Change{prop}", "sku, input", "sku, input")],
                  f"string Sku, {contract} Input", [member(f"public static Reply Change{prop}(string sku, {contract} input)", [
                      f"        var {name} = input.{prop};", f"        if ({check}) return new Reply(400);", *WRITE,
                      "        if (StockRepository.Find(db, sku) is null) return new Reply(404);",
                      f"        StockRepository.Set{prop}(db, sku, {name});", *COMMIT])], [
                      f"        var {name} = request.Input.{prop};", f"        if ({check}) return new Reply(400);", *OPEN, *known,
                      *command("update", update, [bind(column, name), item], "tx"), "        update.ExecuteNonQuery();", *COMMIT], [
                      ("PUT", path.replace("{sku}", "K77"), {name: good}, 204), ("PUT", path.replace("{sku}", "K77"), {name: bad}, 400),
                      ("PUT", path.replace("{sku}", "none"), {name: good}, 404)], "edit")

    entries = ["        using var reader = cmd.ExecuteReader();", "        var rows = new List<StockLogEntry>();",
               "        while (reader.Read()) rows.Add(new(reader.GetInt64(0), reader.GetString(1), reader.GetInt32(2)));"]
    sql = ["SELECT seq, action, units FROM stock_log WHERE sku = $sku ORDER BY seq"]
    stock.method("ListLog", "List<StockLogEntry> ListLog(DbSession db, string sku)", [
        *command("cmd", sql, [sku]), *entries, "        return rows;"])
    stock.add("ListStockLog", [("Get", "/stock/{sku}/log", "string sku", "ListLog", "sku", "sku")], "string Sku", [
        member("public static Reply ListLog(string sku)", [
            "        using var db = new DbSession();", "        if (StockRepository.Find(db, sku) is null) return new Reply(404);",
            "        return new Reply(200, StockRepository.ListLog(db, sku));"])], [
        "        using var db = Storage.Open();",
        *command("find", ["SELECT 1 FROM stock_details WHERE sku = $sku"], [item], "null"),
        "        if (find.ExecuteScalar() is null) return new Reply(404);", *command("cmd", sql, [item], "null"), *entries,
        "        return new Reply(200, rows);"], gets(("/stock/K77/log", 200), ("/stock/none/log", 404)))
    return stock


def reservation_ledger():
    ledger = Ledger("Reservation", "ReservationDetails", ["reader.GetInt64(0)", "reader.GetString(1)", "reader.GetInt32(2)",
                                                          "reader.GetString(3)"])
    columns, states = "SELECT id, sku, quantity, state FROM reservations", '("active" or "cancel" or "dispatch")'
    ident, given = bind("id", "id"), bind("id", "request.Id")
    known = [*command("find", ["SELECT 1 FROM reservations WHERE id = $id"], [given], "null"),
             "        if (find.ExecuteScalar() is null) return new Reply(404);"]
    ledger.add("GetReservation", [("Get", "/reservations/{id:long}", "long id", "Get", "id", "id")], "long Id", [
        member("public static Reply Get(long id)", [
            "        using var db = new DbSession();", "        var reservation = ReservationRepository.Find(db, id);",
            "        if (reservation is null) return new Reply(404);",
            *fill("return new Reply(200, new ReservationDetails(", ["reservation.Id", "reservation.Sku", "reservation.Quantity",
                                                                   "reservation.State"], "));")])], [
        "        using var db = Storage.Open();",
        *command("cmd", ["SELECT sku, quantity, state FROM reservations WHERE id = $id"], [given], "null"),
        "        using var reader = cmd.ExecuteReader();", "        if (!reader.Read()) return new Reply(404);",
        *fill("return new Reply(200, new ReservationDetails(", ["request.Id", "reader.GetString(0)", "reader.GetInt32(1)",
                                                               "reader.GetString(2)"], "));")],
        gets(("/reservations/1", 200), (f"/reservations/{UNKNOWN}", 404)))
    ledger.reading("ListReservations", "List", "/reservations", [f"{columns} ORDER BY id DESC"], probes=gets(("/reservations", 200)))
    ledger.reading("ListReservationsByState", "ListByState", "/reservations/states/{state}",
                   [f"{columns} WHERE state = $state ORDER BY id"], [("string", "state")], f"state is not {states}",
                   gets(("/reservations/states/active", 200), ("/reservations/states/dispatch", 200),
                        ("/reservations/states/other", 400)))
    ledger.reading("SearchReservations", "Search", "/reservations/search",
                   [f"{columns} WHERE sku LIKE '%' || $text || '%' ORDER BY id LIMIT 50"], [("string?", "text")],
                   "string.IsNullOrWhiteSpace(text)", gets(("/reservations/search?text=1", 200), ("/reservations/search", 400)))
    ledger.reading("CountReservations", "Count", "/reservations/count", ["SELECT COUNT(*) FROM reservations"],
                   number="InventoryCount", probes=gets(("/reservations/count", 200)))
    ledger.reading("ListReservationsFromQuantity", "ListFromQuantity", "/reservations/quantity-from/{minimum:int}",
                   [f"{columns} WHERE quantity >= $minimum ORDER BY quantity DESC, id"], [("int", "minimum")],
                   probes=gets(("/reservations/quantity-from/3", 200), ("/reservations/quantity-from/x", 404)))
    ledger.reading("ListReservationsNeededBefore", "ListNeededBefore", "/reservations/needed-before/{date}", [
        "SELECT r.id, r.sku, r.quantity, r.state", "FROM reservations r JOIN reservation_dates d ON d.id = r.id",
        "WHERE d.needed_on < $date ORDER BY d.needed_on, r.id"], [("DateOnly", "date")],
        probes=gets(("/reservations/needed-before/2027-01-01", 200), ("/reservations/needed-before/soon", 400)))
    rows = ["        using var reader = cmd.ExecuteReader();", "        var rows = new List<InventoryStateCount>();",
            "        while (reader.Read()) rows.Add(new(reader.GetString(0), reader.GetInt64(1)));"]
    sql = ["SELECT state, COUNT(*) FROM reservations GROUP BY state ORDER BY state"]
    ledger.method("CountPerState", "List<InventoryStateCount> CountPerState(DbSession db)", [
        *command("cmd", sql), *rows, "        return rows;"])
    ledger.add("CountReservationsPerState", [("Get", "/reservations/states", "", "CountPerState", "", "")], "", [
        member("public static Reply CountPerState()", [
            "        using var db = new DbSession();", "        return new Reply(200, ReservationRepository.CountPerState(db));"])], [
        "        using var db = Storage.Open();", *command("cmd", sql, (), "null"), *rows, "        return new Reply(200, rows);"],
        gets(("/reservations/states", 200)))
    moves = ["        using var reader = cmd.ExecuteReader();", "        var rows = new List<MovementEntry>();",
             *fill("while (reader.Read()) rows.Add(new(", ["reader.GetInt64(0)", "reader.GetInt64(1)", "reader.GetString(2)",
                                                           "reader.GetString(3)"], "));")]
    sql = ["SELECT seq, id, sku, action FROM history WHERE id = $id ORDER BY seq"]
    ledger.method("ListMovements", "List<MovementEntry> ListMovements(DbSession db, long id)", [
        *command("cmd", sql, [ident]), *moves, "        return rows;"])
    absent = "        if (ReservationRepository.Find(db, id) is null) return new Reply(404);"
    ledger.add("ListReservationMovements", [("Get", "/reservations/{id:long}/history", "long id", "ListMovements", "id", "id")],
               "long Id", [member("public static Reply ListMovements(long id)", [
                   "        using var db = new DbSession();", absent,
                   "        return new Reply(200, ReservationRepository.ListMovements(db, id));"])], [
                   "        using var db = Storage.Open();", *known, *command("cmd", sql, [given], "null"), *moves,
                   "        return new Reply(200, rows);"],
               gets(("/reservations/2/history", 200), (f"/reservations/{UNKNOWN}/history", 404)))
    ledger.method("Contact", "string? Contact(DbSession db, long id)", [
        *command("cmd", ["SELECT name FROM reservation_contacts WHERE id = $id"], [ident]),
        "        return cmd.ExecuteScalar() as string;"])
    ledger.add("GetReservationContact", [("Get", "/reservations/{id:long}/contact", "long id", "GetContact", "id", "id")], "long Id", [
        member("public static Reply GetContact(long id)", [
            "        using var db = new DbSession();", "        return ReservationRepository.Contact(db, id) is string name",
            "            ? new Reply(200, new ReservationContact(id, name)) : new Reply(404);"])], [
        "        using var db = Storage.Open();",
        *command("cmd", ["SELECT name FROM reservation_contacts WHERE id = $id"], [given], "null"),
        "        return cmd.ExecuteScalar() is string name",
        "            ? new Reply(200, new ReservationContact(request.Id, name)) : new Reply(404);"],
        gets(("/reservations/1/contact", 200), ("/reservations/2/contact", 404)))
    for feature, prop, tail, column, table, kind, check, good, bad in (
            ("ChangeReservationContact", "Name", "contact", "name", "reservation_contacts", "string",
             "string.IsNullOrWhiteSpace(name) || name.Length > 80", "Dana Fox", ""),
            ("ChangeReservationDate", "NeededOn", "needed-on", "needed_on", "reservation_dates", "DateOnly",
             "neededOn.Year < 2000", "2026-11-02", "1990-01-01")):
        name, method = camel(prop), feature.replace("Reservation", "")
        contract, setter = f"Reservation{method.removeprefix('Change')}Input", f"Set{method.removeprefix('Change')}"
        update = [f"INSERT INTO {table}(id, {column}) VALUES ($id, ${column})",
                  f"ON CONFLICT(id) DO UPDATE SET {column} = excluded.{column}"]
        ledger.method(setter, f"void {setter}(DbSession db, long id, {kind} {name})", [
            *command("cmd", update, [ident, bind(column, name)]), RUN])
        path = f"/reservations/{{id:long}}/{tail}"
        ledger.add(feature, [("Put", path, f"long id, {contract} input", method, "id, input", "id, input")],
                   f"long Id, {contract} Input", [member(f"public static Reply {method}(long id, {contract} input)", [
                       f"        var {name} = input.{prop};", f"        if ({check}) return new Reply(400);", *WRITE, absent,
                       f"        ReservationRepository.{setter}(db, id, {name});", *COMMIT])], [
                       f"        var {name} = request.Input.{prop};", f"        if ({check}) return new Reply(400);", *OPEN,
                       *[line.replace("null, (", "tx, (") for line in known],
                       *command("update", update, [given, bind(column, name)], "tx"), "        update.ExecuteNonQuery();", *COMMIT], [
                       ("PUT", f"/reservations/1/{tail}", {name: good}, 204), ("PUT", f"/reservations/1/{tail}", {name: bad}, 400),
                       ("PUT", f"/reservations/{UNKNOWN}/{tail}", {name: good}, 404)], "edit")
    return ledger


def history_ledger():
    ledger = Ledger("History", "MovementEntry", ["reader.GetInt64(0)", "reader.GetInt64(1)", "reader.GetString(2)",
                                                 "reader.GetString(3)"])
    columns, actions = "SELECT seq, id, sku, action FROM history", 'action is not ("reserve" or "cancel" or "dispatch")'
    seq, given = bind("seq", "seq"), bind("seq", "request.Seq")
    ledger.reading("GetMovement", "Find", "/history/{seq:long}", [f"{columns} WHERE seq = $seq"], [("long", "seq")], single=True,
                   probes=gets(("/history/1", 200), (f"/history/{UNKNOWN}", 404)))
    ledger.reading("CountHistory", "Count", "/history/count", ["SELECT COUNT(*) FROM history"], number="InventoryCount",
                   probes=gets(("/history/count", 200)))
    ledger.reading("ListHistoryByAction", "ListByAction", "/history/actions/{action}",
                   [f"{columns} WHERE action = $action ORDER BY seq"], [("string", "action")], actions,
                   gets(("/history/actions/reserve", 200), ("/history/actions/dispatch", 200), ("/history/actions/other", 400)))
    ledger.reading("CountHistoryByAction", "CountByAction", "/history/actions/{action}/count",
                   ["SELECT COUNT(*) FROM history WHERE action = $action"], [("string", "action")], actions,
                   gets(("/history/actions/reserve/count", 200), ("/history/actions/other/count", 400)), number="InventoryCount")
    ledger.reading("GetLatestMovement", "FindLatest", "/history/latest", [f"{columns} ORDER BY seq DESC LIMIT 1"], single=True,
                   probes=gets(("/history/latest", 200)))
    ledger.reading("ListHistoryAfter", "ListAfter", "/history/after/{seq:long}", [f"{columns} WHERE seq > $seq ORDER BY seq"],
                   [("long", "seq")], probes=gets(("/history/after/1", 200), (f"/history/after/{UNKNOWN}", 200)))
    ledger.reading("ListHistoryBefore", "ListBefore", "/history/before/{seq:long}",
                   [f"{columns} WHERE seq < $seq ORDER BY seq DESC LIMIT 100"], [("long", "seq")],
                   probes=gets(("/history/before/3", 200), ("/history/before/x", 404)))
    rows = ["        using var reader = cmd.ExecuteReader();", "        var rows = new List<MovementCount>();",
            "        while (reader.Read()) rows.Add(new(reader.GetString(0), reader.GetInt64(1)));"]
    sql = ["SELECT action, COUNT(*) FROM history GROUP BY action ORDER BY action"]
    ledger.method("CountPerAction", "List<MovementCount> CountPerAction(DbSession db)", [
        *command("cmd", sql), *rows, "        return rows;"])
    ledger.add("CountHistoryPerAction", [("Get", "/history/actions", "", "CountPerAction", "", "")], "", [
        member("public static Reply CountPerAction()", [
            "        using var db = new DbSession();", "        return new Reply(200, HistoryRepository.CountPerAction(db));"])], [
        "        using var db = Storage.Open();", *command("cmd", sql, (), "null"), *rows, "        return new Reply(200, rows);"],
        gets(("/history/actions", 200)))
    open_checks = "seq NOT IN (SELECT seq FROM history_checks)"
    ledger.reading("ListUncheckedHistory", "ListUnchecked", "/history/unchecked", [f"{columns} WHERE {open_checks} ORDER BY seq"],
                   probes=gets(("/history/unchecked", 200)))
    ledger.reading("CountUncheckedHistory", "CountUnchecked", "/history/unchecked/count",
                   [f"SELECT COUNT(*) FROM history WHERE {open_checks}"], number="InventoryCount",
                   probes=gets(("/history/unchecked/count", 200)))
    ledger.method("Checker", "string? Checker(DbSession db, long seq)", [
        *command("cmd", ["SELECT checked_by FROM history_checks WHERE seq = $seq"], [seq]),
        "        return cmd.ExecuteScalar() as string;"])
    ledger.method("AddCheck", "void AddCheck(DbSession db, long seq, string checkedBy)", [
        *command("cmd", ["INSERT INTO history_checks(seq, checked_by) VALUES ($seq, $name)"], [seq, bind("name", "checkedBy")]), RUN])
    ledger.method("RemoveCheck", "void RemoveCheck(DbSession db, long seq)", [
        *command("cmd", ["DELETE FROM history_checks WHERE seq = $seq"], [seq]), RUN])
    test = "        if (string.IsNullOrWhiteSpace(checkedBy) || checkedBy.Length > 60) return new Reply(400);"
    path = "/history/{seq:long}/check"
    ledger.add("CheckMovement", [("Put", path, "long seq, MovementCheckInput input", "Check", "seq, input", "seq, input")],
               "long Seq, MovementCheckInput Input", [member("public static Reply Check(long seq, MovementCheckInput input)", [
                   "        var checkedBy = input.CheckedBy;", test, *WRITE,
                   "        if (HistoryRepository.Find(db, seq) is null) return new Reply(404);",
                   "        if (HistoryRepository.Checker(db, seq) is not null) return new Reply(409);",
                   "        HistoryRepository.AddCheck(db, seq, checkedBy);", *COMMIT])], [
                   "        var checkedBy = request.Input.CheckedBy;", test, *OPEN,
                   *command("find", ["SELECT 1 FROM history WHERE seq = $seq"], [given], "tx"),
                   "        if (find.ExecuteScalar() is null) return new Reply(404);",
                   *command("done", ["SELECT 1 FROM history_checks WHERE seq = $seq"], [given], "tx"),
                   "        if (done.ExecuteScalar() is not null) return new Reply(409);",
                   *command("insert", ["INSERT INTO history_checks(seq, checked_by) VALUES ($seq, $name)"],
                            [given, bind("name", "checkedBy")], "tx"), "        insert.ExecuteNonQuery();", *COMMIT], [
                   ("PUT", "/history/1/check", {"checkedBy": "Robin"}, 204), ("PUT", "/history/1/check", {"checkedBy": "Kim"}, 409),
                   ("PUT", "/history/2/check", {"checkedBy": ""}, 400), (f"PUT", f"/history/{UNKNOWN}/check", {"checkedBy": "Kim"}, 404)],
               "edit")
    ledger.add("UncheckMovement", [("Delete", path, "long seq", "Uncheck", "seq", "seq")], "long Seq", [
        member("public static Reply Uncheck(long seq)", [
            *WRITE, "        if (HistoryRepository.Checker(db, seq) is null) return new Reply(404);",
            "        HistoryRepository.RemoveCheck(db, seq);", *COMMIT])], [
        *OPEN, *command("find", ["SELECT 1 FROM history_checks WHERE seq = $seq"], [given], "tx"),
        "        if (find.ExecuteScalar() is null) return new Reply(404);",
        *command("delete", ["DELETE FROM history_checks WHERE seq = $seq"], [given], "tx"),
        "        delete.ExecuteNonQuery();", *COMMIT], [("DELETE", "/history/2/check", None, 404)], "edit")
    return ledger


class Stockroom:
    """The inventory area: five operations of the small service with the same kind of growth around them."""

    name = "Inventory"
    SLICES = {"Stock": ["Lookup"], "History": ["ListHistory"], "Reservation": ["Reserve", "Complete"]}
    CONTRACTS = [("StockLevel", ["string Sku", "long Units"]),
                 ("StockItemInput", ["string? Sku", "units", "string? Description", "string? Location", "reorderLevel"]),
                 ("StockDetails", ["string Sku", "long Units", "string Description", "string Location", "int ReorderLevel",
                                   "string State"]),
                 ("StockReceiptInput", ["units"]), ("StockLocationInput", ["string? Location"]),
                 ("StockReorderLevelInput", ["reorderLevel"]), ("StockLogEntry", ["long Seq", "string Action", "int Units"]),
                 ("ReservationDetails", ["long Id", "string Sku", "int Quantity", "string State"]),
                 ("ReservationContact", ["long Id", "string Name"]), ("ReservationContactInput", ["string? Name"]),
                 ("ReservationDateInput", ["DateOnly NeededOn"]),
                 ("MovementEntry", ["long Seq", "long Id", "string Sku", "string Action"]),
                 ("MovementCount", ["string Action", "long Count"]), ("MovementCheckInput", ["string? CheckedBy"]),
                 ("InventoryCount", ["long Count"]), ("InventorySum", ["long Total"]),
                 ("InventoryStateCount", ["string State", "long Count"])]
    TABLES = [
        "CREATE TABLE IF NOT EXISTS stock_details(sku TEXT PRIMARY KEY, description TEXT NOT NULL,",
        "    location TEXT NOT NULL, reorder_level INTEGER NOT NULL, state TEXT NOT NULL);",
        "CREATE TABLE IF NOT EXISTS stock_log(seq INTEGER PRIMARY KEY, sku TEXT NOT NULL, action TEXT NOT NULL,",
        "    units INTEGER NOT NULL);",
        "CREATE TABLE IF NOT EXISTS reservation_contacts(id INTEGER PRIMARY KEY, name TEXT NOT NULL);",
        "CREATE TABLE IF NOT EXISTS reservation_dates(id INTEGER PRIMARY KEY, needed_on TEXT NOT NULL);",
        "CREATE TABLE IF NOT EXISTS history_checks(seq INTEGER PRIMARY KEY, checked_by TEXT NOT NULL);",
        "INSERT OR IGNORE INTO stock_details SELECT sku, 'Standard part', 'Main store', 10, 'open' FROM stock;"]

    def __init__(self):
        self.entities = [stock_ledger(), history_ledger(), reservation_ledger()]
        lines_of = [line for line in small("layered", "Endpoints/Inventory.cs").splitlines() if "app.Map" in line]
        for entity in self.entities:
            _, members = small_members(f"Services/{entity.service}.cs")
            base = []
            for feature in self.SLICES[entity.name]:
                op = Operation(entity, feature, [], [], [], "", [], kind="small")
                op.text = small("vertical-slice", f"Features/{feature}/{feature}Handler.cs")
                mine = {"Reserve": members[:1], "Complete": members[1:]}.get(feature, members)
                op.members = mine
                names = re.findall(r"public static Reply (\w+)\(", "\n".join(mine))
                op.lines = [line for line in lines_of for name in names if f"{entity.service}.{name}(" in line]
                op.endpoints = lambda op=op: op.lines
                op.routes = [(m[1], m[2], "", "", "", "") for m in
                             (re.search(r'app\.Map(\w+)\("([^"]+)"', line) for line in op.lines)]
                base.append(op)
            dice = Dice(f"Inventory/{entity.name}/operations")
            entity.operations = interleave(base, dice.shuffled(entity.operations), dice)

    def operations(self):
        return [op for entity in self.entities for op in entity.operations]

    def contracts(self):
        numbers = {"units": "int Units", "reorderLevel": "int ReorderLevel"}
        body = [line for name, fields in self.CONTRACTS for line in record("public", name, [
            f"[property: JsonNumberHandling(JsonNumberHandling.Strict)] {numbers[f]}" if f in numbers else f for f in fields])]
        return lines("using System.Text.Json.Serialization;", "", *body)

    def tables(self):
        return tables_file(self.name, [f"            {line}" for line in self.TABLES], {})

    def layered(self):
        files = {"Endpoints/Inventory.cs": map_class("Inventory", [line for op in self.operations() for line in op.endpoints()]),
                 "Data/DbSession.cs": small("layered", "Data/DbSession.cs"),
                 "Models/Reservation.cs": small("layered", "Models/Reservation.cs"),
                 "Models/StockItem.cs": lines(*record("internal", "StockItem", [
                     "string Sku", "long Units", "string Description", "string Location", "int ReorderLevel", "string State"]))}
        for entity in self.entities:
            members = [text for op in entity.operations for text in op.members]
            files[f"Services/{entity.service}.cs"] = lines(
                f"internal static class {entity.service}", "{", "\n\n".join(members), "}")
            head, base = small_members(f"Data/{entity.repo}.cs")
            dice = Dice(f"Inventory/{entity.name}/repository")
            methods = interleave(base, entity.methods.values(), dice)
            methods.append(member(f"private static List<{entity.row}> Read(SqliteCommand cmd)", [*entity.rows(), "        return rows;"]))
            files[f"Data/{entity.repo}.cs"] = lines(
                "using Microsoft.Data.Sqlite;", "", head.rstrip("\n"), "{", "\n\n".join(methods), "}")
        return files

    def slices(self):
        files = {f"Features/Inventory/{op.feature}/{op.feature}Handler.cs": op.slice() for op in self.operations()}
        files["Features/Inventory/Inventory.cs"] = map_class(
            "Inventory", [f"        {op.feature}Handler.Map(app);" for op in self.operations()])
        return files

    def script(self):
        def reserve(quantity, sku="A12", expect=201):
            return Step("POST", "/reservations", {"sku": sku, "quantity": quantity}, expect)

        reads = [probe for op in self.operations() for probe in op.probes if probe[0] == "GET"]
        steps = [Step(m, p, b, None) for m, p, b, _ in reads] + [
            reserve(2), reserve(3), reserve(4), reserve(5), reserve(3, "B34", 409), reserve(1, "none", 404), reserve(0, expect=400),
            Step("POST", "/reservations/2/cancel", {}, 204), Step("POST", "/reservations/3/dispatch", {}, 204),
            Step("POST", "/reservations/3/cancel", {}, 409), Step("GET", "/stock/A12", None, 200), Step("GET", "/history", None, 200)]
        # A write that later requests depend on comes before the reads.
        for name in ("RegisterStock", "ReceiveStock", "SwitchStock", "ChangeStockLocation", "ChangeStockReorderLevel",
                     "ChangeReservationContact", "ChangeReservationDate", "CheckMovement"):
            steps += [Step(*probe) for op in self.operations() if op.feature == name for probe in op.probes]
        steps += [Step(*probe) for probe in reads]
        return steps + [Step("DELETE", "/history/1/check", None, 204), Step("DELETE", "/history/1/check", None, 404),
                        Step("GET", "/history/unchecked", None, 200), Step("GET", "/reservations/2", None, 200)]


def specification(areas=None):
    texts = [line for line in AREAS.strip().splitlines()]
    if areas is not None:
        if not 0 <= areas <= len(texts):
            raise ValueError(f"areas must be between 0 and {len(texts)}")
        texts = texts[:areas]
    return [Stockroom(), *(Area(text) for text in texts)]


def generate(design, areas=None, specified=None):
    """Return the complete project as {path: text}."""
    if design not in DESIGNS:
        raise ValueError(f"design must be one of {', '.join(DESIGNS)}")
    company = specified or specification(areas)
    names = [area.name for area in company]
    files = {name: small(design, name) for name in ("Stockroom.csproj", "Contracts.cs", "Storage.cs")}
    files["Program.cs"] = lines(
        "Storage.Initialize();", "Schema.Initialize();", "var app = WebApplication.CreateBuilder(args).Build();",
        *(f"{name}.Map(app);" for name in names), "app.Run();")
    files["Schema.cs"] = lines(
        "internal static class Schema", "{", "    internal static void Initialize()", "    {",
        "        using var db = Storage.Open();", "        using var tx = db.BeginTransaction();",
        *(f"        {name}Tables.Create(db, tx);" for name in names), "        tx.Commit();", "    }", "}")
    for area in company:
        files[f"Contracts/{area.name}.cs"] = area.contracts()
        files[f"Tables/{area.name}.cs"] = area.tables()
        files |= area.layered() if design == "layered" else area.slices()
    return dict(sorted(files.items()))


def routes(company):
    """Every route with its area, entity and example requests taken from the script."""
    result = []
    for area in company:
        script = [step.data() for step in area.script()]
        for entity in area.entities:
            for op in entity.operations:
                for route in op.routes:
                    pattern = re.compile("[^/]+".join(re.escape(part) for part in re.split(r"\{[^}]+\}", route[1])) + r"(\?.*)?$")
                    examples = [step for step in script if step["method"] == route[0].upper() and pattern.match(step["path"])]
                    result.append({"area": area.name, "entity": entity.name, "feature": op.feature, "method": route[0].upper(),
                                   "route": route[1], "existing": op.kind == "small", "examples": examples[:4]})
    return result


def measure(company):
    """Size of both designs by kind of file and operations per entity."""
    report = {}
    kinds = {"Endpoints": "endpoint", "Services": "service", "Data": "repository", "Models": "model", "Contracts": "contracts",
             "Tables": "tables"}
    inventory = {"layered": ("Stock", "History", "Reservation"), "vertical-slice": ()}
    for design in DESIGNS:
        files = generate(design, specified=company)
        groups, own = {}, {}
        for path, text in files.items():
            size = text.count("\n")
            top = path.split("/")[0]
            kind = "handler" if path.endswith("Handler.cs") else "area list" if top == "Features" else kinds.get(top, "root")
            groups.setdefault(kind, []).append(size)
            if "/Inventory" in path or any(re.search(rf"/{n}(Service|Repository|Item)?\.cs$", path) for n in inventory[design]):
                own[path] = size
        report[design] = {
            "files": len(files), "lines": sum(t.count("\n") for t in files.values()), "characters": sum(map(len, files.values())),
            "kinds": {kind: {"files": len(sizes), "lines": sum(sizes), "median": statistics.median(sizes),
                             "p90": sorted(sizes)[int(len(sizes) * .9)], "max": max(sizes)} for kind, sizes in groups.items()},
            "inventory": own}
    counts = {entity.name: sum(len(op.routes) for op in entity.operations) for area in company for entity in area.entities}
    others = list(counts.values())[3:]
    report["operations"] = {"entities": len(counts), "areas": len(company), "routes": sum(counts.values()),
                            "per entity": dict(sorted(Counter(others).items())),
                            "median": statistics.median(others) if others else None,
                            "inventory": {name: counts[name] for name in ("Stock", "History", "Reservation")}}
    return report


class Service:
    """A published service on loopback with its own fresh database."""

    def __init__(self, app):
        self.app, self.port, self.ids, self.last = Path(app), free_port(), {}, {}

    def __enter__(self):
        self.directory = tempfile.TemporaryDirectory(prefix="stockroom-", ignore_cleanup_errors=True)
        command_line = ["dotnet", str(self.app)] if self.app.suffix == ".dll" else [str(self.app)]
        started = time.monotonic()
        self.process = subprocess.Popen(
            [*command_line, f"--urls=http://127.0.0.1:{self.port}", "--Logging:LogLevel:Default=Critical"],
            cwd=self.directory.name, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while True:
            if self.process.poll() is not None:
                raise RuntimeError(f"{self.app} exited with status {self.process.returncode}")
            self.connection = HTTPConnection("127.0.0.1", self.port, timeout=30)
            try:
                if self.send("GET", "/stock/A12")[0] == 200:
                    break
            except OSError:
                self.connection.close()
                if time.monotonic() - started > 120:
                    self.__exit__()
                    raise
            time.sleep(.05)
        self.seconds = time.monotonic() - started
        return self

    def __exit__(self, *_):
        self.connection.close()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.directory.cleanup()

    def send(self, method, path, body=None):
        data = None if body is None else json.dumps(body)
        self.connection.request(method, path, data, {} if data is None else {"Content-Type": "application/json"})
        response = self.connection.getresponse()
        return response.status, response.read()

    def fill(self, value):
        """Replace <Vehicle> by its last id and <Vehicle.plate> by a field of the last accepted body."""
        whole = re.fullmatch(r"<(\w+)>", value)
        if whole:
            return self.ids[whole[1]]
        return re.sub(r"<(\w+)(?:\.(\w+))?>", lambda m: str(self.last[m[1]][m[2]] if m[2] else self.ids[m[1]]), value)

    def perform(self, step):
        body = step.body and {k: self.fill(v) if isinstance(v, str) else v for k, v in step.body.items()}
        status, data = self.send(step.method, self.fill(step.path), body)
        if step.save and status == 201:
            self.ids[step.save], self.last[step.save] = json.loads(data)["id"], body
        changed = re.search(r"/<(\w+)>/", step.path)
        if step.method == "PUT" and changed and status == 204:
            self.last[changed[1]] = self.last[changed[1]] | body
        return status, data


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def compare(first, second, company):
    """Send the script of every area to two published services and describe the differences."""
    report = {"requests": 0, "writes": 0, "statuses": Counter(), "differences": [], "unexpected": [], "areas": {}}
    table = [(re.compile("[^/?]+".join(re.escape(part) for part in re.split(r"\{[^}]+\}", route[1])) + r"(\?.*)?$"),
              route[0].upper(), route[1]) for area in company for op in area.operations() for route in op.routes]
    by_method = {}
    for pattern, method, route in table:
        by_method.setdefault((method, route.split("/")[1], route.count("/")), []).append((pattern, method, route))
    good = set()
    with Service(first) as one, Service(second) as two:
        report["startup"] = {str(first): round(one.seconds, 2), str(second): round(two.seconds, 2)}
        for area in company:
            count = 0
            for step in area.script():
                try:
                    a, b = one.perform(step), two.perform(step)
                except KeyError as error:
                    report["unexpected"].append(f"{step.method} {step.path}: nothing saved for {error}")
                    continue
                count += 1
                report["statuses"][a[0]] += 1
                report["writes"] += step.method != "GET" and a[0] < 300
                if a != b:
                    report["differences"].append(f"{step.method} {step.path} {step.body}: {a} / {b}")
                if step.expect is not None and a[0] != step.expect:
                    report["unexpected"].append(f"{step.method} {step.path} {step.body}: {a[0]}, specified {step.expect}")
                if a[0] >= 500:
                    report["unexpected"].append(f"{step.method} {step.path} {step.body}: {a[0]}")
                if a[0] < 300:
                    path = step.path.split("?")[0]
                    candidates = by_method.get((step.method, path.split("/")[1], path.count("/")), [])
                    matches = [(route.count("{"), method, route) for pattern, method, route in candidates if pattern.match(step.path)]
                    if matches:
                        good.add(min(matches)[1:])
            report["areas"][area.name] = count
            report["requests"] += count
    report["routes"] = len(table)
    report["routes without success"] = sorted(f"{m} {r}" for _, m, r in table if (m, r) not in good)
    report["statuses"] = dict(sorted(report["statuses"].items()))
    report["requests per area"] = [min(report["areas"].values()), max(report["areas"].values())]
    return report


def write(files, directory):
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise SystemExit(f"{directory} is not empty")
    for path, text in files.items():
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--design", choices=DESIGNS)
    parser.add_argument("--out", type=Path, help="empty or new directory for the project")
    parser.add_argument("--areas", type=int, help="number of areas besides inventory, default all")
    parser.add_argument("--routes", action="store_true", help="print the routes with example requests and the whole request "
                        "script as JSON, <Vehicle> stands for the id that the last creation with save Vehicle returned")
    parser.add_argument("--measure", action="store_true", help="print the sizes of both designs as JSON")
    parser.add_argument("--compare", nargs=2, type=Path, metavar="APP", help="two published services that must answer alike")
    args = parser.parse_args()
    company = specification(args.areas)
    if args.routes:
        script = [{"area": area.name, **step.data()} for area in company for step in area.script()]
        print(json.dumps({"routes": routes(company), "script": script}, indent=1))
    elif args.measure:
        print(json.dumps(measure(company), indent=1))
    elif args.compare:
        report = compare(*(app.resolve(strict=True) for app in args.compare), company)
        shown = {**report, "differences": report["differences"][:20], "unexpected": report["unexpected"][:20]}
        shown["difference count"], shown["unexpected count"] = len(report["differences"]), len(report["unexpected"])
        del shown["areas"]
        print(json.dumps(shown, indent=1))
        return 1 if report["differences"] or report["unexpected"] else 0
    elif args.design and args.out:
        write(generate(args.design, specified=company), args.out)
    else:
        parser.error("give --design and --out, or --routes, --measure or --compare")
    return 0


if __name__ == "__main__":
    sys.exit(main())
