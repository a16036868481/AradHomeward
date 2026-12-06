; Entered only from the cleared-room follower path. Output is a navigation
; waypoint, which still goes through the native walkability and movement plan.
SelectDoorFollowPoint PROC
    push ebp
    mov ebp, esp
    sub esp, 52
    movups [ebp - 20], xmm1
    movups [ebp - 36], xmm2
    movups [ebp - 52], xmm3
    push ebx
    push esi
    mov ebx, ecx                    ; native trail sampler instance
    mov esi, [ebp + 18h]            ; output point

    cmp byte ptr [edi + 548h], 0    ; native fresh leader pose
    je UseNativeSample
    movzx eax, byte ptr [edi + 0ch] ; party seat
    cmp eax, 3
    ja UseNativeSample
    imul eax, 12
    add eax, 18
    cvtsi2ss xmm2, eax
    movss dword ptr [ebp - 4], xmm2

    mov eax, [edi + 290h]
    and eax, 7fffffffh
    cmp eax, 47800000h
    jae UseNativeSample
    mov eax, [edi + 294h]
    and eax, 7fffffffh
    cmp eax, 47800000h
    jae UseNativeSample
    mov eax, [edi + 298h]
    and eax, 7fffffffh
    cmp eax, 47800000h
    jae UseNativeSample

    call SampleOriginalAge
    test al, al
    jne SampleReady
    ; After a room load or a stopped leader, the original lookback can
    ; have no matching entry even though we have recent positions.
    push esi
    push 0
    push 120
    push dword ptr [ebp + 0ch]
    push dword ptr [ebp + 8]
    mov ecx, ebx
    call NativeTrailSample
    test al, al
    je UseCompanionDirection
SampleReady:
    movss xmm0, dword ptr [esi]
    subss xmm0, dword ptr [edi + 290h]
    movss xmm1, dword ptr [esi + 4]
    subss xmm1, dword ptr [edi + 294h]
    call DistanceSquared
    movd eax, xmm2
    cmp eax, 41800000h             ; less than four pixels gives no stable direction
    jb UseCompanionDirection
    cmp eax, 46800000h             ; above 128 pixels may be a stale jump
    ja UseCompanionDirection
    movss xmm3, dword ptr [ebp - 4]
    mulss xmm3, xmm3
    comiss xmm2, xmm3
    jae FoundPoint                 ; retain a suitable exact recorded point
    jmp ProjectPoint

UseCompanionDirection:
    ; Use the direction from the current leader to this companion.
    cmp byte ptr [edi + 328h], 0
    je UseLateralPoint
    movss xmm0, dword ptr [edi + 30ch]
    subss xmm0, dword ptr [edi + 290h]
    movss xmm1, dword ptr [edi + 310h]
    subss xmm1, dword ptr [edi + 294h]
    call DistanceSquared
    movd eax, xmm2
    cmp eax, 41800000h
    jb UseLateralPoint
    cmp eax, 50800000h
    jbe ProjectPoint

UseLateralPoint:
    ; A stacked companion has no usable direction. Split the seats over
    ; the two sides before asking the native navigation planner for a route.
    pxor xmm0, xmm0
    movss xmm1, dword ptr [ebp - 4]
    test byte ptr [edi + 0ch], 1
    jz StorePoint
    pxor xmm3, xmm3
    subss xmm3, xmm1
    movss xmm1, xmm3
    jmp StorePoint

ProjectPoint:
    sqrtss xmm2, xmm2
    movss xmm3, dword ptr [ebp - 4]
    divss xmm3, xmm2
    mulss xmm0, xmm3
    mulss xmm1, xmm3
StorePoint:
    addss xmm0, dword ptr [edi + 290h]
    addss xmm1, dword ptr [edi + 294h]
    movss dword ptr [esi], xmm0
    movss dword ptr [esi + 4], xmm1
    mov eax, [edi + 298h]
    mov [esi + 8], eax
FoundPoint:
    mov al, 1
    jmp ReturnPoint
UseNativeSample:
    call SampleOriginalAge
ReturnPoint:
    pop esi
    pop ebx
    movups xmm1, [ebp - 20]
    movups xmm2, [ebp - 36]
    movups xmm3, [ebp - 52]
    mov esp, ebp
    pop ebp
    ret 14h

SampleOriginalAge:
    push esi
    push dword ptr [ebp + 14h]
    push dword ptr [ebp + 10h]
    push dword ptr [ebp + 0ch]
    push dword ptr [ebp + 8]
    mov ecx, ebx
    call NativeTrailSample
    ret
DistanceSquared:
    movss xmm2, xmm0
    mulss xmm2, xmm0
    movss xmm3, xmm1
    mulss xmm3, xmm1
    addss xmm2, xmm3
    ret
SelectDoorFollowPoint ENDP
